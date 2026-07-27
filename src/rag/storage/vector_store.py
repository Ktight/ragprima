"""向量存储实现 (M2.2)。

- InMemoryVectorStore: 无依赖, 余弦相似度暴力检索, 用于 demo/测试。
- (预留) ChromaVectorStore: 生产可换, 通过工厂切换。
支持 tenant_id + index_version 过滤 (NFR-7 多租户预留)。
"""

from __future__ import annotations

import math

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


def _match_filters(chunk: Chunk, filters: dict) -> bool:
    for key, val in filters.items():
        if chunk.metadata.get(key) != val:
            return False
    return True


def build_vector_store(settings) -> VectorStore:
    backend = settings.storage.vector_backend
    if backend == "memory":
        return InMemoryVectorStore()
    if backend == "chroma":  # pragma: no cover - 可选依赖
        from rag.storage.chroma_store import ChromaVectorStore

        return ChromaVectorStore(settings.storage.index_dir)
    raise ValueError(f"未知 vector_backend: {backend}")
