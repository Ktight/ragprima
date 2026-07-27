"""Redis-backed cache, memory and renewable distributed locks."""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from redis import Redis, WatchError

from rag.agent.memory import ShortTermMemory
from rag.models import Answer


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RedisAnswerCache:
    """Shared exact-query answer cache with tenant/version isolation and TTL."""

    def __init__(self, url: str, ttl_seconds: int = 3600, key_prefix: str = "rag"):
        self._redis = Redis.from_url(url, decode_responses=True, protocol=2)
        self._ttl = ttl_seconds
        self._prefix = f"{key_prefix}:answer"

    def _key(self, question: str, tenant_id: str, index_version: str) -> str:
        digest = hashlib.sha256(question.strip().encode("utf-8")).hexdigest()
        return f"{self._prefix}:{tenant_id}:{index_version}:{digest}"

    def get(self, question: str, tenant_id: str, index_version: str) -> Answer | None:
        value = self._redis.get(self._key(question, tenant_id, index_version))
        if value is None:
            return None
        return Answer.model_validate_json(value).model_copy(update={"cached": True})

    def put(self, question: str, answer: Answer, tenant_id: str, index_version: str) -> None:
        if answer.fallback:
            return
        self._redis.set(
            self._key(question, tenant_id, index_version),
            answer.model_dump_json(),
            ex=self._ttl,
        )

    def invalidate_version(self, index_version: str) -> None:
        self._delete_pattern(f"{self._prefix}:*:{index_version}:*")

    def clear(self) -> None:
        self._delete_pattern(f"{self._prefix}:*")

    def _delete_pattern(self, pattern: str) -> None:
        batch: list[str] = []
        for key in self._redis.scan_iter(match=pattern, count=500):
            batch.append(key)
            if len(batch) == 500:
                self._redis.delete(*batch)
                batch.clear()
        if batch:
            self._redis.delete(*batch)

    def close(self) -> None:
        self._redis.close()

    def ping(self) -> bool:
        return bool(self._redis.ping())


class RedisShortTermMemory(ShortTermMemory):
    def __init__(
        self,
        url: str,
        window: int = 6,
        ttl_seconds: int = 86400,
        key_prefix: str = "rag",
    ):
        self._redis = Redis.from_url(url, decode_responses=True, protocol=2)
        self._window = window
        self._ttl = ttl_seconds
        self._prefix = f"{key_prefix}:session"

    def _key(self, session_id: str) -> str:
        return f"{self._prefix}:{session_id}"

    def append(self, session_id: str, role: str, content: str) -> None:
        if not session_id:
            return
        key = self._key(session_id)
        item = json.dumps(
            {"role": role, "content": content, "ts": _now()},
            ensure_ascii=False,
        )
        with self._redis.pipeline(transaction=True) as pipe:
            pipe.rpush(key, item)
            pipe.ltrim(key, -self._window, -1)
            pipe.expire(key, self._ttl)
            pipe.execute()

    def recent(self, session_id: str) -> list[dict]:
        return [
            json.loads(item)
            for item in self._redis.lrange(self._key(session_id), 0, -1)
        ]

    def as_context(self, session_id: str) -> str:
        messages = self.recent(session_id)
        if not messages:
            return ""
        return "【历史对话】\n" + "\n".join(
            f"{message['role']}: {message['content']}" for message in messages
        )

    def close(self) -> None:
        self._redis.close()


class RedisLongTermMemory:
    """Shared profile store using optimistic transactions to avoid lost updates."""

    def __init__(self, url: str, key_prefix: str = "rag"):
        self._redis = Redis.from_url(url, decode_responses=True, protocol=2)
        self._prefix = f"{key_prefix}:profile"
        self._closed = False

    def _key(self, tenant_id: str, user_id: str) -> str:
        return f"{self._prefix}:{tenant_id}:{user_id}"

    def get_profile(self, tenant_id: str, user_id: str) -> dict:
        values = self._redis.hgetall(self._key(tenant_id, user_id))
        return {
            "preferences": json.loads(values.get("preferences", "{}")),
            "facts": json.loads(values.get("facts", "[]")),
        }

    def remember(
        self,
        tenant_id: str,
        user_id: str,
        preferences: dict | None = None,
        fact: str | None = None,
        wait: bool = False,
    ) -> None:
        del wait
        if self._closed:
            raise RuntimeError("long-term memory is closed")
        key = self._key(tenant_id, user_id)
        for _ in range(5):
            with self._redis.pipeline() as pipe:
                try:
                    pipe.watch(key)
                    values = pipe.hgetall(key)
                    current_preferences = json.loads(values.get("preferences", "{}"))
                    facts = json.loads(values.get("facts", "[]"))
                    current_preferences.update(preferences or {})
                    if fact and fact not in facts:
                        facts.append(fact)
                    pipe.multi()
                    pipe.hset(
                        key,
                        mapping={
                            "preferences": json.dumps(
                                current_preferences, ensure_ascii=False
                            ),
                            "facts": json.dumps(facts, ensure_ascii=False),
                            "updated_at": _now(),
                        },
                    )
                    pipe.execute()
                    return
                except WatchError:
                    continue
        raise RuntimeError("profile update conflicted repeatedly")

    def as_context(self, tenant_id: str, user_id: str) -> str:
        profile = self.get_profile(tenant_id, user_id)
        parts: list[str] = []
        if profile["preferences"]:
            parts.append(
                "偏好: " + json.dumps(profile["preferences"], ensure_ascii=False)
            )
        if profile["facts"]:
            parts.append("已知: " + "; ".join(profile["facts"]))
        return "【用户画像】\n" + "\n".join(parts) if parts else ""

    def close(self) -> None:
        self._closed = True
        self._redis.close()


class RedisCoordinator:
    """Renewable per-tenant lock for index mutation workflows."""

    _RENEW = """
    if redis.call('get', KEYS[1]) == ARGV[1] then
      return redis.call('expire', KEYS[1], ARGV[2])
    end
    return 0
    """
    _RELEASE = """
    if redis.call('get', KEYS[1]) == ARGV[1] then
      return redis.call('del', KEYS[1])
    end
    return 0
    """

    def __init__(self, url: str, ttl_seconds: int = 900, key_prefix: str = "rag"):
        self._redis = Redis.from_url(url, decode_responses=True, protocol=2)
        self._ttl = ttl_seconds
        self._prefix = f"{key_prefix}:lock"

    @contextmanager
    def ingest_lock(self, tenant_id: str) -> Iterator[None]:
        key = f"{self._prefix}:ingest:{tenant_id}"
        token = uuid.uuid4().hex
        if not self._redis.set(key, token, nx=True, ex=self._ttl):
            raise RuntimeError(f"tenant {tenant_id} already has an indexing operation")
        stop = threading.Event()

        def renew() -> None:
            while not stop.wait(max(1, self._ttl // 3)):
                if not self._redis.eval(self._RENEW, 1, key, token, self._ttl):
                    return

        watchdog = threading.Thread(
            target=renew,
            name="redis-ingest-lock-renew",
            daemon=True,
        )
        watchdog.start()
        try:
            yield
        finally:
            stop.set()
            watchdog.join(timeout=2)
            self._redis.eval(self._RELEASE, 1, key, token)

    def close(self) -> None:
        self._redis.close()
