"""稀疏索引 (BM25) 实现 (M2.3)。

内置纯 Python BM25 (无依赖), 支持 tenant_id + index_version 过滤。
捕捉精确关键词命中, 与密集向量互补 (ragmerge §2.3)。
"""

from __future__ import annotations

import json
import math
import sqlite3
import threading
from collections import Counter
from pathlib import Path

from rag.interfaces.base import SparseIndex
from rag.models import Chunk, ScoredChunk
from rag.text_utils import tokenize as _tokenize


class BM25SparseIndex(SparseIndex):
    """经典 BM25 (k1=1.5, b=0.75)。"""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self._chunks: list[Chunk] = []
        self._tokens: list[list[str]] = []
        self._df: Counter = Counter()
        self._avgdl: float = 0.0

    def add(self, chunks: list[Chunk]) -> None:
        for chunk in chunks:
            toks = _tokenize(chunk.text)
            self._chunks.append(chunk)
            self._tokens.append(toks)
            for term in set(toks):
                self._df[term] += 1
        self._recompute_avgdl()

    def _recompute_avgdl(self) -> None:
        if self._tokens:
            self._avgdl = sum(len(t) for t in self._tokens) / len(self._tokens)

    def query(
        self,
        query: str,
        top_n: int,
        tenant_id: str = "default",
        index_version: str | None = None,
    ) -> list[ScoredChunk]:
        q_terms = _tokenize(query)
        scoped = [
            (chunk, toks)
            for chunk, toks in zip(self._chunks, self._tokens)
            if chunk.tenant_id == tenant_id
            and (index_version is None or chunk.index_version == index_version)
        ]
        scoped_df: Counter = Counter()
        for _, toks in scoped:
            for term in set(toks):
                scoped_df[term] += 1
        avgdl = (
            sum(len(toks) for _, toks in scoped) / len(scoped) if scoped else 0.0
        )
        results: list[ScoredChunk] = []
        for chunk, toks in scoped:
            score = self._score(q_terms, toks, len(scoped), scoped_df, avgdl)
            if score > 0:
                results.append(ScoredChunk(chunk=chunk, score=score, source="sparse"))
        results.sort(key=lambda s: s.score, reverse=True)
        return results[:top_n]

    def _score(
        self,
        q_terms: list[str],
        doc_tokens: list[str],
        corpus_size: int,
        document_frequency: Counter,
        avgdl: float,
    ) -> float:
        if not doc_tokens:
            return 0.0
        freq = Counter(doc_tokens)
        dl = len(doc_tokens)
        score = 0.0
        for term in q_terms:
            if term not in freq:
                continue
            tf = freq[term]
            df = document_frequency.get(term, 0)
            idf = math.log(1 + (corpus_size - df + 0.5) / (df + 0.5))
            denom = tf + self.k1 * (1 - self.b + self.b * dl / (avgdl or 1.0))
            score += idf * (tf * (self.k1 + 1)) / denom
        return score

    def delete_version(self, index_version: str) -> None:
        kept = [
            (c, t)
            for c, t in zip(self._chunks, self._tokens)
            if c.index_version != index_version
        ]
        self._chunks = [c for c, _ in kept]
        self._tokens = [t for _, t in kept]
        self._df = Counter()
        for toks in self._tokens:
            for term in set(toks):
                self._df[term] += 1
        self._recompute_avgdl()


class SQLiteSparseIndex(SparseIndex):
    """Persistent BM25 corpus with tenant-local statistics."""

    def __init__(self, db_path: Path, k1: float = 1.5, b: float = 0.75):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.k1 = k1
        self.b = b
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.RLock()
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sparse_chunks (
                chunk_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                index_version TEXT NOT NULL,
                chunk_json TEXT NOT NULL,
                tokens_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_sparse_scope
            ON sparse_chunks(tenant_id, index_version);
            """
        )
        self._conn.commit()

    def add(self, chunks: list[Chunk]) -> None:
        rows = [
            (
                chunk.chunk_id,
                chunk.tenant_id,
                chunk.index_version,
                chunk.model_dump_json(),
                json.dumps(_tokenize(chunk.text), ensure_ascii=False),
            )
            for chunk in chunks
        ]
        with self._lock, self._conn:
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO sparse_chunks
                (chunk_id, tenant_id, index_version, chunk_json, tokens_json)
                VALUES (?,?,?,?,?)
                """,
                rows,
            )

    def query(
        self,
        query: str,
        top_n: int,
        tenant_id: str = "default",
        index_version: str | None = None,
    ) -> list[ScoredChunk]:
        sql = (
            "SELECT chunk_json, tokens_json FROM sparse_chunks WHERE tenant_id=?"
        )
        params: list[str] = [tenant_id]
        if index_version is not None:
            sql += " AND index_version=?"
            params.append(index_version)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        corpus = [
            (Chunk.model_validate_json(row["chunk_json"]), json.loads(row["tokens_json"]))
            for row in rows
        ]
        document_frequency: Counter = Counter()
        for _, tokens in corpus:
            for term in set(tokens):
                document_frequency[term] += 1
        avgdl = (
            sum(len(tokens) for _, tokens in corpus) / len(corpus) if corpus else 0.0
        )
        q_terms = _tokenize(query)
        scorer = BM25SparseIndex(self.k1, self.b)
        results = []
        for chunk, tokens in corpus:
            score = scorer._score(
                q_terms, tokens, len(corpus), document_frequency, avgdl
            )
            if score > 0:
                results.append(
                    ScoredChunk(chunk=chunk, score=score, source="sparse")
                )
        results.sort(key=lambda item: item.score, reverse=True)
        return results[:top_n]

    def delete_version(self, index_version: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM sparse_chunks WHERE index_version=?", (index_version,)
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def build_sparse_index(settings) -> SparseIndex:
    backend = settings.storage.sparse_backend
    if backend == "sqlite":
        db_path = (
            settings.storage.sparse_db
            or settings.storage.metadata_db.parent / "sparse.db"
        )
        return SQLiteSparseIndex(db_path)
    if backend == "memory":
        return BM25SparseIndex()
    if backend == "postgres":
        from rag.storage.postgres_store import PostgresSparseIndex

        return PostgresSparseIndex(
            settings.storage.postgres_dsn.get_secret_value(),
            settings.storage.postgres_pool_min_size,
            settings.storage.postgres_pool_max_size,
        )
    raise ValueError(f"未知 sparse_backend: {backend}")
