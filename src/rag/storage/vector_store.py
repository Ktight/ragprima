"""向量存储实现 (M2.2)。

- InMemoryVectorStore: 无依赖, 余弦相似度暴力检索, 用于 demo/测试。
- (预留) ChromaVectorStore: 生产可换, 通过工厂切换。
支持 tenant_id + index_version 过滤 (NFR-7 多租户预留)。
"""

from __future__ import annotations

import json
import math
import sqlite3
import threading
from pathlib import Path

from rag.interfaces.base import VectorStore
from rag.models import Chunk, ScoredChunk


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class InMemoryVectorStore(VectorStore):
    def __init__(self):
        self._vectors: dict[str, list[float]] = {}
        self._chunks: dict[str, Chunk] = {}

    def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        for chunk, vec in zip(chunks, vectors):
            self._vectors[chunk.chunk_id] = vec
            self._chunks[chunk.chunk_id] = chunk

    def query(
        self,
        vector: list[float],
        top_n: int,
        tenant_id: str = "default",
        index_version: str | None = None,
        filters: dict | None = None,
    ) -> list[ScoredChunk]:
        results: list[ScoredChunk] = []
        for cid, vec in self._vectors.items():
            chunk = self._chunks[cid]
            if chunk.tenant_id != tenant_id:
                continue
            if index_version is not None and chunk.index_version != index_version:
                continue
            if filters and not _match_filters(chunk, filters):
                continue
            results.append(
                ScoredChunk(chunk=chunk, score=_cosine(vector, vec), source="dense")
            )
        results.sort(key=lambda s: s.score, reverse=True)
        return results[:top_n]

    def get_chunk(self, chunk_id: str) -> Chunk | None:
        return self._chunks.get(chunk_id)

    def delete_version(self, index_version: str) -> None:
        to_del = [
            cid for cid, c in self._chunks.items() if c.index_version == index_version
        ]
        for cid in to_del:
            self._vectors.pop(cid, None)
            self._chunks.pop(cid, None)


class SQLiteVectorStore(VectorStore):
    """Dependency-free persistent vector store for local and single-node delivery."""

    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.RLock()
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS vectors (
                chunk_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                index_version TEXT NOT NULL,
                vector_json TEXT NOT NULL,
                chunk_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_vectors_scope
            ON vectors(tenant_id, index_version);
            """
        )
        self._conn.commit()

    def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        rows = [
            (
                chunk.chunk_id,
                chunk.tenant_id,
                chunk.index_version,
                json.dumps(vector),
                chunk.model_dump_json(),
            )
            for chunk, vector in zip(chunks, vectors)
        ]
        with self._lock, self._conn:
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO vectors
                (chunk_id, tenant_id, index_version, vector_json, chunk_json)
                VALUES (?,?,?,?,?)
                """,
                rows,
            )

    def query(
        self,
        vector: list[float],
        top_n: int,
        tenant_id: str = "default",
        index_version: str | None = None,
        filters: dict | None = None,
    ) -> list[ScoredChunk]:
        sql = "SELECT vector_json, chunk_json FROM vectors WHERE tenant_id=?"
        params: list[str] = [tenant_id]
        if index_version is not None:
            sql += " AND index_version=?"
            params.append(index_version)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        results = []
        for row in rows:
            chunk = Chunk.model_validate_json(row["chunk_json"])
            if filters and not _match_filters(chunk, filters):
                continue
            stored_vector = json.loads(row["vector_json"])
            results.append(
                ScoredChunk(
                    chunk=chunk,
                    score=_cosine(vector, stored_vector),
                    source="dense",
                )
            )
        results.sort(key=lambda item: item.score, reverse=True)
        return results[:top_n]

    def get_chunk(self, chunk_id: str) -> Chunk | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT chunk_json FROM vectors WHERE chunk_id=?", (chunk_id,)
            ).fetchone()
        return Chunk.model_validate_json(row["chunk_json"]) if row else None

    def delete_version(self, index_version: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM vectors WHERE index_version=?", (index_version,)
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def _match_filters(chunk: Chunk, filters: dict) -> bool:
    for key, val in filters.items():
        if chunk.metadata.get(key) != val:
            return False
    return True


def build_vector_store(settings) -> VectorStore:
    backend = settings.storage.vector_backend
    if backend == "sqlite":
        db_path = (
            settings.storage.vector_db
            or settings.storage.metadata_db.parent / "vectors.db"
        )
        return SQLiteVectorStore(db_path)
    if backend == "memory":
        return InMemoryVectorStore()
    if backend == "chroma":  # pragma: no cover - 可选依赖
        from rag.storage.chroma_store import ChromaVectorStore

        return ChromaVectorStore(settings.storage.index_dir)
    if backend == "postgres":
        from rag.storage.postgres_store import PostgresVectorStore

        return PostgresVectorStore(
            settings.storage.postgres_dsn.get_secret_value(),
            settings.models.embedding_dimension,
            settings.storage.postgres_pool_min_size,
            settings.storage.postgres_pool_max_size,
        )
    raise ValueError(f"未知 vector_backend: {backend}")
