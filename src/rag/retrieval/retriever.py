"""在线检索编排 (M3, ragmerge §3)。

黄金顺序: 预检索 -> 混合召回(向量+BM25 并行) -> RRF 融合 -> 重排 -> 置信度 -> 后检索。
输出干净上下文 (Top-K ScoredChunk) 供生成层使用。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from rag.config import Settings
from rag.interfaces.base import Embedder, Reranker, SparseIndex, VectorStore
from rag.models import ScoredChunk
from rag.observability import get_logger
from rag.retrieval.fusion import reciprocal_rank_fusion
from rag.retrieval.post_retrieval import (
    compress_context,
    mmr_dedup,
    recursive_parent_expand,
)
from rag.retrieval.pre_retrieval import PreparedQuery, prepare_query

log = get_logger(__name__)


@dataclass
class RetrievalResult:
    chunks: list[ScoredChunk]
    confidence: float
    prepared: PreparedQuery
    below_threshold: bool = False
    metrics: dict = field(default_factory=dict)


class Retriever:
    def __init__(
        self,
        settings: Settings,
        embedder: Embedder,
        reranker: Reranker,
        vector_store: VectorStore,
        sparse_index: SparseIndex,
        node_index: dict | None = None,
    ):
        self.settings = settings
        self.embedder = embedder
        self.reranker = reranker
        self.vector_store = vector_store
        self.sparse_index = sparse_index
        self.node_index = node_index or {}
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="recall")

    def retrieve(
        self,
        question: str,
        tenant_id: str = "default",
        index_version: str | None = None,
        filters: dict | None = None,
    ) -> RetrievalResult:
        rs = self.settings.retrieval
        prepared = prepare_query(question)
        merged_filters = {**prepared.filters, **(filters or {})} or None

        # 混合召回: 向量 + BM25 并行 (独立线程, 防慢 IO 互阻塞 -> FR-4.2)
        dense_future = self._executor.submit(
            self._dense_recall, prepared, tenant_id, index_version, merged_filters
        )
        sparse_future = self._executor.submit(
            self._sparse_recall, prepared, tenant_id, index_version
        )
        dense = dense_future.result()
        sparse = sparse_future.result()

        fused = reciprocal_rank_fusion([dense, sparse], top_k=rs.rrf_top_k, k=rs.rrf_k)
        if not fused:
            return RetrievalResult([], 0.0, prepared, below_threshold=True,
                                   metrics={"recall": 0})

        reranked = self.reranker.rerank(question, fused, top_k=rs.rerank_top_k)
        confidence = reranked[0].score if reranked else 0.0
        below = confidence < rs.confidence_threshold

        # 后检索
        query_vec = self.embedder.embed_one(question)
        expanded = recursive_parent_expand(
            reranked, self.node_index, decay=rs.recursive_decay, max_depth=rs.recursive_max_depth
        )
        deduped = mmr_dedup(query_vec, expanded, self.embedder, top_k=rs.rerank_top_k + 2)
        compressed = compress_context(deduped, rs.max_context_tokens)

        return RetrievalResult(
            chunks=compressed,
            confidence=confidence,
            prepared=prepared,
            below_threshold=below,
            metrics={
                "dense_recall": len(dense),
                "sparse_recall": len(sparse),
                "fused": len(fused),
                "reranked": len(reranked),
                "final": len(compressed),
            },
        )

    def _dense_recall(self, prepared, tenant_id, index_version, filters) -> list[ScoredChunk]:
        results: list[ScoredChunk] = []
        for q in prepared.all_queries:
            vec = self.embedder.embed_one(q)
            results.extend(
                self.vector_store.query(vec, self.settings.retrieval.recall_top_n,
                                        tenant_id, index_version, filters)
            )
        return self._dedup(results)

    def _sparse_recall(self, prepared, tenant_id, index_version) -> list[ScoredChunk]:
        results: list[ScoredChunk] = []
        for q in prepared.all_queries:
            results.extend(
                self.sparse_index.query(q, self.settings.retrieval.recall_top_n,
                                        tenant_id, index_version)
            )
        return self._dedup(results)

    @staticmethod
    def _dedup(results: list[ScoredChunk]) -> list[ScoredChunk]:
        best: dict[str, ScoredChunk] = {}
        for sc in results:
            cur = best.get(sc.chunk.chunk_id)
            if cur is None or sc.score > cur.score:
                best[sc.chunk.chunk_id] = sc
        return sorted(best.values(), key=lambda s: s.score, reverse=True)
