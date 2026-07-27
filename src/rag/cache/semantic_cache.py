"""语义缓存 (M5.1-M5.2 / FR-4.1, ragmerge 性能优化)。

对相似问题 (相似度 >= 阈值) 直接返回历史答案, 跳过检索+生成全链路。
随 index_version 变更失效 (M5.2)。
"""

from __future__ import annotations

import math

from rag.interfaces.base import Embedder
from rag.models import Answer


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class SemanticCache:
    def __init__(self, embedder: Embedder, threshold: float = 0.95):
        self.embedder = embedder
        self.threshold = threshold
        self._entries: list[tuple[list[float], Answer, str, str]] = []  # vec, answer, tenant, version

    def get(self, question: str, tenant_id: str, index_version: str) -> Answer | None:
        if not self._entries:
            return None
        qv = self.embedder.embed_one(question)
        best: Answer | None = None
        best_sim = self.threshold
        for vec, ans, tenant, version in self._entries:
            if tenant != tenant_id or version != index_version:
                continue
            sim = _cosine(qv, vec)
            if sim >= best_sim:
                best_sim, best = sim, ans
        if best is not None:
            cached = best.model_copy(update={"cached": True})
            return cached
        return None

    def put(self, question: str, answer: Answer, tenant_id: str, index_version: str) -> None:
        if answer.fallback:
            return  # 不缓存兜底答案
        qv = self.embedder.embed_one(question)
        self._entries.append((qv, answer, tenant_id, index_version))

    def invalidate_version(self, index_version: str) -> None:
        self._entries = [e for e in self._entries if e[3] != index_version]

    def clear(self) -> None:
        self._entries.clear()
