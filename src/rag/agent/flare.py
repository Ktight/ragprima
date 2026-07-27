"""FLARE 迭代检索 (A4, ragmerge §6.3 / rag5)。

Forward-Looking Active REtrieval: 生成草稿 → 识别低置信度片段 →
以该片段为新 Query 补检索 (附原文引用防跑偏) → 合并上下文重生成。
熔断: 新旧 query 相似度 > stall_similarity 视为原地踏步, 终止。

mock LLM 无 logprobs, 以 '标记词' 近似低置信度: 草稿中出现占位/不确定表述
(如 '无法确定'、'?') 即触发补检索; 真实部署替换为 token logprob 阈值。
"""

from __future__ import annotations

import re

from rag.config import Settings
from rag.interfaces.base import Embedder
from rag.observability import get_logger
from rag.text_utils import tokenize

log = get_logger(__name__)

_LOW_CONF_MARKERS = ("无法确定", "不确定", "未提及", "不清楚", "可能", "大概", "？", "?")


def has_low_confidence(draft: str) -> bool:
    return any(m in draft for m in _LOW_CONF_MARKERS)


def extract_lookahead_query(draft: str, question: str) -> str:
    """从低置信度草稿中提取需补检索的片段, 附原问题引用防跑偏 (ragmerge 铁律)。"""
    sentences = [s for s in re.split(r"[。！？.!?]", draft) if s.strip()]
    target = ""
    for s in sentences:
        if has_low_confidence(s):
            target = s.strip()
            break
    if not target:
        target = sentences[-1].strip() if sentences else ""
    cleaned = re.sub(r"(无法确定|不确定|未提及|不清楚|可能|大概|[？?])", "", target).strip()
    # 附原问题关键词, 确保 "有据可依"
    return f"{question} {cleaned}".strip()


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def is_stalled(prev_query: str, new_query: str, embedder: Embedder,
               threshold: float) -> bool:
    """新旧 query 高度相似 -> 原地踏步熔断。"""
    if set(tokenize(prev_query)) == set(tokenize(new_query)):
        return True
    va, vb = embedder.embed_one(prev_query), embedder.embed_one(new_query)
    return _cosine(va, vb) >= threshold


class FlarePlanner:
    """供环形循环在 Re-plan 阶段调用, 决定下一轮 FLARE query。"""

    def __init__(self, settings: Settings, embedder: Embedder):
        self.settings = settings
        self.embedder = embedder

    def next_query(self, draft: str, question: str, prev_query: str) -> str | None:
        if not has_low_confidence(draft):
            return None  # 草稿有把握, 无需补检索
        new_q = extract_lookahead_query(draft, question)
        if is_stalled(prev_query, new_q, self.embedder,
                      self.settings.agent.stall_similarity):
            log.info("[flare] 原地踏步熔断, 停止迭代检索")
            return None
        log.info("[flare] 触发补检索: %r", new_q)
        return new_q
