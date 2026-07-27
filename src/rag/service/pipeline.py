"""在线问答 Pipeline 编排 (M6.3 / ragmerge §4 顺序+条件模式)。

顺序基线: (语义缓存) -> 检索 -> (置信度条件) -> 生成 -> 溯源。
统一 TraceId、指标采集、异常降级兜底 (M6.4)。
阶段二可在此插入 Agent 环形节点而不改动核心组件。
"""

from __future__ import annotations

import time

from rag.cache.semantic_cache import SemanticCache
from rag.generation.generator import SAFE_FALLBACK_TEXT, Generator
from rag.models import Answer, QueryRequest
from rag.observability import get_logger, trace_context
from rag.observability.metrics import METRICS
from rag.retrieval.retriever import Retriever
from rag.safety import prompt_injection_reason

log = get_logger(__name__)


class QueryPipeline:
    def __init__(
        self,
        retriever: Retriever,
        generator: Generator,
        index_version: str,
        cache: SemanticCache | None = None,
    ):
        self.retriever = retriever
        self.generator = generator
        self.index_version = index_version
        self.cache = cache

    def run(self, request: QueryRequest) -> Answer:
        with trace_context() as trace_id:
            start = time.perf_counter()
            METRICS.incr("query.total")
            try:
                answer = self._run_inner(request, trace_id)
            except Exception as e:  # 兜底降级, 不抛未捕获异常 (M6.4 / NFR-3)
                log.exception("pipeline 异常, 走兜底: %s", e)
                METRICS.incr("query.error")
                answer = Answer(text=SAFE_FALLBACK_TEXT, confidence=0.0,
                                trace_id=trace_id, fallback=True)
            elapsed = (time.perf_counter() - start) * 1000
            METRICS.observe("query.latency_ms", elapsed)
            log.info("query 完成 %.1fms cached=%s fallback=%s conf=%.3f",
                     elapsed, answer.cached, answer.fallback, answer.confidence)
            return answer

    def _run_inner(self, request: QueryRequest, trace_id: str) -> Answer:
        safety_reason = prompt_injection_reason(request.question)
        if safety_reason:
            METRICS.incr(f"safety.blocked.{safety_reason}")
            log.warning("blocked unsafe query: %s", safety_reason)
            return Answer(
                text=SAFE_FALLBACK_TEXT,
                confidence=0.0,
                trace_id=trace_id,
                fallback=True,
            )

        # 语义缓存 (条件短路)
        if self.cache is not None:
            hit = self.cache.get(request.question, request.tenant_id, self.index_version)
            if hit is not None:
                METRICS.incr("cache.hit")
                hit.trace_id = trace_id
                return hit
            METRICS.incr("cache.miss")

        retrieval = self.retriever.retrieve(
            request.question,
            tenant_id=request.tenant_id,
            index_version=self.index_version,
            filters=request.filters,
        )
        METRICS.observe("retrieval.confidence", retrieval.confidence)
        for k, v in retrieval.metrics.items():
            METRICS.observe(f"retrieval.{k}", float(v))

        answer = self.generator.generate(request.question, retrieval)

        if self.cache is not None and not answer.fallback:
            self.cache.put(request.question, answer, request.tenant_id, self.index_version)
        return answer
