"""跨 Agent 记忆 (A5, raga1 §三)。

- ShortTermMemory: 会话级工作记忆 (最近 N 条), 默认内存实现, 接口预留 Redis。
- LongTermMemory: 长期结构化记忆 (用户画像/偏好/事实), SQLite 持久化, 异步写入。
"""

from __future__ import annotations

import json
import sqlite3
import threading
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from rag.observability import get_logger

log = get_logger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ShortTermMemory(ABC):
    @abstractmethod
    def append(self, session_id: str, role: str, content: str) -> None: ...

    @abstractmethod
    def recent(self, session_id: str) -> list[dict]: ...

    @abstractmethod
    def as_context(self, session_id: str) -> str: ...


class InMemoryShortTerm(ShortTermMemory):
    """进程内会话记忆。生产可替换为 Redis 实现同一接口。"""

    def __init__(self, window: int = 6):
        self._window = window
        self._store: dict[str, deque] = defaultdict(lambda: deque(maxlen=window))
        self._lock = threading.Lock()

    def append(self, session_id: str, role: str, content: str) -> None:
        if not session_id:
            return
        with self._lock:
            self._store[session_id].append({"role": role, "content": content, "ts": _now()})

    def recent(self, session_id: str) -> list[dict]:
        with self._lock:
            return list(self._store.get(session_id, []))

    def as_context(self, session_id: str) -> str:
        msgs = self.recent(session_id)
        if not msgs:
            return ""
        lines = [f"{m['role']}: {m['content']}" for m in msgs]
        return "【历史对话】\n" + "\n".join(lines)


class LongTermMemory:
    """长期结构化记忆: 用户画像 (偏好 + 事实), SQLite 持久化。

    异步写入 (后台线程), 不阻塞主问答链路 (raga1: 读写分离/异步落库)。
    """

    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="memory-write")
        self._closed = False
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS user_profiles (
                tenant_id TEXT,
                user_id TEXT,
                preferences TEXT,
                facts TEXT,
                updated_at TEXT,
                PRIMARY KEY (tenant_id, user_id)
            );
            """
        )
        self._conn.commit()

    def get_profile(self, tenant_id: str, user_id: str) -> dict:
        with self._lock:
            row = self._conn.execute(
                "SELECT preferences, facts FROM user_profiles WHERE tenant_id=? AND user_id=?",
                (tenant_id, user_id),
            ).fetchone()
        if not row:
            return {"preferences": {}, "facts": []}
        return {
            "preferences": json.loads(row["preferences"] or "{}"),
            "facts": json.loads(row["facts"] or "[]"),
        }

    def _write(self, tenant_id: str, user_id: str, preferences: dict, facts: list) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO user_profiles VALUES (?,?,?,?,?)",
                (tenant_id, user_id, json.dumps(preferences, ensure_ascii=False),
                 json.dumps(facts, ensure_ascii=False), _now()),
            )
            self._conn.commit()

    def remember(
        self,
        tenant_id: str,
        user_id: str,
        preferences: dict | None = None,
        fact: str | None = None,
        wait: bool = False,
    ) -> None:
        """合并更新画像。默认后台异步落库 (wait=True 用于测试确定性)。"""
        if self._closed:
            raise RuntimeError("long-term memory is closed")
        current = self.get_profile(tenant_id, user_id)
        prefs = {**current["preferences"], **(preferences or {})}
        facts = list(current["facts"])
        if fact and fact not in facts:
            facts.append(fact)

        if wait:
            self._write(tenant_id, user_id, prefs, facts)
            return
        self._executor.submit(
            self._safe_write, tenant_id, user_id, prefs, facts
        )

    def _safe_write(self, *args) -> None:
        try:
            self._write(*args)
        except Exception as e:  # noqa: BLE001
            log.warning("长期记忆写入失败 (已忽略, 不影响主链路): %s", e)

    def as_context(self, tenant_id: str, user_id: str) -> str:
        p = self.get_profile(tenant_id, user_id)
        if not p["preferences"] and not p["facts"]:
            return ""
        parts = []
        if p["preferences"]:
            parts.append("偏好: " + json.dumps(p["preferences"], ensure_ascii=False))
        if p["facts"]:
            parts.append("已知: " + "; ".join(p["facts"]))
        return "【用户画像】\n" + "\n".join(parts)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._executor.shutdown(wait=True, cancel_futures=False)
        with self._lock:
            self._conn.close()
