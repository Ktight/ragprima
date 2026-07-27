"""三层漏斗路由 (A1, raga1 §三)。

L1 规则 (正则/词典, 零 LLM) → L2 语义 (embedding 相似度) → L3 LLM 推理 (独立短超时)。
命中即返回, 逐层升级, 成本从低到高。L3 超时/失败回退默认意图 (纯 QA)。
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from rag.agent.models import Intent, RouteDecision, RouteLayer
from rag.config import Settings
from rag.interfaces.base import Embedder, LLMClient
from rag.observability import get_logger

log = get_logger(__name__)


L1_RULES: list[tuple[re.Pattern, Intent]] = [
    (re.compile(r"(总结|概述|综述|全文|大意|归纳)"), Intent.SUMMARIZE),
    (re.compile(r"(计算|算一下|等于多少|[0-9]+\s*[+\-*/×÷]\s*[0-9]+)"), Intent.TOOL),
    (re.compile(r"(查订单|订单号|退单|物流|快递单)"), Intent.TOOL),
    (re.compile(r"(你好|谢谢|再见|你是谁|哈喽)"), Intent.CHITCHAT),
    (re.compile(r"(对比|区别|相比|和.+的关系|为什么|如何影响|推导|多个)"), Intent.MULTI_HOP),
]

REASONING_INTENTS = {Intent.MULTI_HOP, Intent.TOOL}

INTENT_ANCHORS: dict[Intent, list[str]] = {
    Intent.SUMMARIZE: ["总结这篇文档的主要内容", "概述全文", "归纳要点"],
    Intent.MULTI_HOP: ["对比 A 和 B 的差异并分析原因", "多步推理得出结论", "综合多个来源回答"],
    Intent.TOOL: ["帮我计算这个数值", "查询订单状态", "调用外部接口获取数据"],
    Intent.CHITCHAT: ["你好呀", "谢谢你的帮助", "你是谁"],
    Intent.QA: ["这是什么", "定义是什么", "某个事实是什么"],
}


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))  # 向量已归一化


class Router:
    def __init__(self, settings: Settings, embedder: Embedder, llm: LLMClient):
        self.settings = settings
        self.embedder = embedder
        self.llm = llm
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="route-l3")
        self._anchor_vecs: dict[Intent, list[list[float]]] = {}

    def _ensure_anchors(self) -> None:
        if self._anchor_vecs:
            return
        for intent, texts in INTENT_ANCHORS.items():
            self._anchor_vecs[intent] = self.embedder.embed(texts)

    def route(self, question: str) -> RouteDecision:
        d = self._l1(question)
        if d is not None:
            return d
        d = self._l2(question)
        if d is not None:
            return d
        d = self._l3(question)
        if d is not None:
            return d
        return RouteDecision(
            intent=Intent.QA, need_reasoning=False, confidence=0.0,
            layer=RouteLayer.DEFAULT, reason="全部漏斗未命中, 回退默认 QA",
        )

    def _l1(self, question: str) -> RouteDecision | None:
        for pattern, intent in L1_RULES:
            if pattern.search(question):
                log.info("路由 L1 命中 intent=%s", intent.value)
                return RouteDecision(
                    intent=intent,
                    need_reasoning=intent in REASONING_INTENTS,
                    confidence=1.0,
                    layer=RouteLayer.L1,
                    reason=f"规则命中: {pattern.pattern}",
                )
        return None

    def _l2(self, question: str) -> RouteDecision | None:
        self._ensure_anchors()
        qv = self.embedder.embed_one(question)
        best_intent, best_score = Intent.QA, -1.0
        for intent, vecs in self._anchor_vecs.items():
            score = max(_cosine(qv, v) for v in vecs)
            if score > best_score:
                best_intent, best_score = intent, score
        if best_score >= self.settings.agent.l2_intent_threshold:
            log.info("路由 L2 命中 intent=%s score=%.3f", best_intent.value, best_score)
            return RouteDecision(
                intent=best_intent,
                need_reasoning=best_intent in REASONING_INTENTS,
                confidence=best_score,
                layer=RouteLayer.L2,
                reason=f"语义相似度 {best_score:.3f}",
            )
        return None

    def _l3(self, question: str) -> RouteDecision | None:
        prompt = (
            "判断用户问题的意图, 只输出下列之一: "
            "qa/summarize/multi_hop/tool/chitchat。\n问题: " + question + "\n意图:"
        )
        future = self._executor.submit(self.llm.generate, prompt)
        try:
            raw = future.result(timeout=self.settings.agent.l3_timeout)
        except (FutureTimeout, Exception) as e:  # noqa: BLE001
            log.warning("路由 L3 失败/超时, 回退默认: %s", e)
            return None
        intent = self._parse_intent(raw)
        log.info("路由 L3 判定 intent=%s raw=%r", intent.value, raw[:40])
        return RouteDecision(
            intent=intent,
            need_reasoning=intent in REASONING_INTENTS,
            confidence=0.7,
            layer=RouteLayer.L3,
            reason="LLM 推理",
        )

    @staticmethod
    def _parse_intent(raw: str) -> Intent:
        low = (raw or "").lower()
        for intent in (Intent.MULTI_HOP, Intent.SUMMARIZE, Intent.TOOL,
                       Intent.CHITCHAT, Intent.QA):
            if intent.value in low:
                return intent
        return Intent.QA
