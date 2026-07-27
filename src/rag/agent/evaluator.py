"""CRAG 评估器 + Self-RAG 反思 (A3, rag5 / ragmerge §5)。

CRAG: 对检索结果整体打分 → 绿灯(直接用)/黄灯(补检索)/红灯(重写Query再搜)。
Self-RAG: 判定证据是否充分/矛盾, 不足触发再检索。

默认用规则评估 (mock 下确定性可测); 传入 llm 时可用 LLM 反思 (轻量模型, 成本护栏)。
"""

from __future__ import annotations

from rag.agent.models import Evaluation, Verdict
from rag.config import Settings
from rag.interfaces.base import LLMClient
from rag.models import ScoredChunk
from rag.observability import get_logger
from rag.text_utils import tokenize

log = get_logger(__name__)


class Evaluator:
    def __init__(self, settings: Settings, llm: LLMClient | None = None):
        self.settings = settings
        self.llm = llm

    def evaluate(self, question: str, chunks: list[ScoredChunk]) -> Evaluation:
        """CRAG 三灯 + Self-RAG 充分性判定 (规则实现)。"""
        rs = self.settings.retrieval
        if not chunks:
            return Evaluation(
                verdict=Verdict.RED, confidence=0.0, sufficient=False,
                reason="无检索结果", next_query=self._rewrite(question),
            )

        top = chunks[0].score
        coverage = self._coverage(question, chunks)

        # 绿灯: 高分且查询覆盖充分
        if top >= rs.confidence_threshold and coverage >= 0.6:
            return Evaluation(
                verdict=Verdict.GREEN, confidence=top, sufficient=True,
                reason=f"top={top:.3f} coverage={coverage:.2f} 证据充分",
            )
        # 红灯: 分数过低, 需重写 query 再搜
        if top < rs.confidence_threshold * 0.6:
            return Evaluation(
                verdict=Verdict.RED, confidence=top, sufficient=False,
                reason=f"top={top:.3f} 过低, 重写检索",
                next_query=self._rewrite(question),
            )
        # 黄灯: 有点相关但不充分, 补充检索
        return Evaluation(
            verdict=Verdict.YELLOW, confidence=top, sufficient=False,
            reason=f"top={top:.3f} coverage={coverage:.2f} 需补充",
            next_query=self._expand(question, chunks),
        )

    @staticmethod
    def _coverage(question: str, chunks: list[ScoredChunk]) -> float:
        q = set(tokenize(question))
        if not q:
            return 0.0
        ctx = set()
        for sc in chunks:
            ctx |= set(tokenize(sc.chunk.text))
        return len(q & ctx) / len(q)

    def _rewrite(self, question: str) -> str:
        """红灯改写: 去疑问词提取核心。有 llm 时可换 LLM 改写。"""
        import re

        core = re.sub(r"[?？。.！!，,]", "", question)
        core = re.sub(r"^(请问|如何|怎么|什么是|怎样|是否|为什么)", "", core).strip()
        return core or question

    def _expand(self, question: str, chunks: list[ScoredChunk]) -> str:
        """黄灯补检索: 用问题 + 已命中片段的关键词组合成新 query (附原文防跑偏)。"""
        q_tokens = set(tokenize(question))
        top_tokens = [t for t in tokenize(chunks[0].chunk.text) if t not in q_tokens]
        extra = "".join(top_tokens[:8])
        return f"{question} {extra}".strip()
