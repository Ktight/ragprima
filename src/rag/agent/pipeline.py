"""Agentic 问答编排 (A8, 需求分析-阶段2 §七)。

记忆注入 → 三层漏斗路由 → (纯查询走静态 RAG / 需推理走环形循环) →
冲突仲裁 → 工具调用 → 记忆异步落库。统一 TraceId / 指标 / 异常兜底。
"""

from __future__ import annotations

import time

from rag.agent.arbiter import Arbiter, Decision
from rag.agent.loop import AgentLoop
from rag.agent.memory import ShortTermMemory
from rag.agent.models import AgentAnswer, AgentState, Intent
from rag.agent.router import Router
from rag.agent.tools import ToolRegistry
from rag.config import Settings
from rag.generation.generator import SAFE_FALLBACK_TEXT, Generator
from rag.models import Answer, QueryRequest
from rag.observability import get_logger, trace_context
from rag.observability.metrics import METRICS
from rag.safety import prompt_injection_reason
from rag.service.pipeline import QueryPipeline

log = get_logger(__name__)


class AgentPipeline:
    def __init__(
        self,
        settings: Settings,
        router: Router,
        loop: AgentLoop,
        static_pipeline: QueryPipeline,
        generator: Generator,
        arbiter: Arbiter,
        tools: ToolRegistry,
        short_term: ShortTermMemory,
        long_term,
        index_version: str,
    ):
        self.settings = settings
        self.router = router
        self.loop = loop
        self.static_pipeline = static_pipeline
        self.generator = generator
        self.arbiter = arbiter
        self.tools = tools
        self.short_term = short_term
        self.long_term = long_term
        self.index_version = index_version

    def run(self, request: QueryRequest) -> AgentAnswer:
        with trace_context() as trace_id:
            start = time.perf_counter()
            METRICS.incr("agent.total")
            try:
                answer = self._run_inner(request, trace_id)
            except Exception as e:  # noqa: BLE001  兜底降级 (NFR-A4)
                log.exception("agent pipeline 异常, 走兜底: %s", e)
                METRICS.incr("agent.error")
                answer = AgentAnswer(text=SAFE_FALLBACK_TEXT, confidence=0.0,
                                     trace_id=trace_id, fallback=True,
                                     stop_reason="error")
            elapsed = (time.perf_counter() - start) * 1000
            METRICS.observe("agent.latency_ms", elapsed)
            log.info("agent 完成 %.1fms turns=%d route=%s fallback=%s",
                     elapsed, answer.turns,
                     answer.route.intent.value if answer.route else "-", answer.fallback)
            return answer

    def _run_inner(self, request: QueryRequest, trace_id: str) -> AgentAnswer:
        sid = request.session_id or ""
        if sid and request.tenant_id != "default":
            sid = f"{request.tenant_id}:{sid}"

        safety_reason = prompt_injection_reason(request.question)
        if safety_reason:
            METRICS.incr(f"safety.blocked.{safety_reason}")
            log.warning("blocked unsafe agent query: %s", safety_reason)
            return AgentAnswer(
                text=SAFE_FALLBACK_TEXT,
                confidence=0.0,
                trace_id=trace_id,
                fallback=True,
                stop_reason=f"safety:{safety_reason}",
            )

        # 1. 路由 (漏斗)
        route = self.router.route(request.question)
        METRICS.incr(f"agent.route.{route.layer.value}")

        # 2. 闲聊直接回复, 不走检索
        if route.intent == Intent.CHITCHAT:
            ans = AgentAnswer(text="你好, 我是领域知识助手, 请问有什么可以帮您?",
                              confidence=1.0, trace_id=trace_id, route=route)
            self._remember(sid, request, ans.text)
            return ans

        # 3. 工具意图 -> 工具调用
        tool_calls = []
        if route.intent == Intent.TOOL:
            tc = self._maybe_tool(request.question)
            if tc is not None:
                tool_calls.append(tc)
                if tc.ok:
                    ans = AgentAnswer(text=f"工具结果: {tc.result}", confidence=1.0,
                                      trace_id=trace_id, route=route, tool_calls=tool_calls)
                    self._remember(sid, request, ans.text)
                    return ans

        # 4. 纯查询走静态 RAG; 需推理走环形循环
        if not route.need_reasoning:
            base: Answer = self.static_pipeline.run(request)
            ans = AgentAnswer.from_answer(base, turns=1, route=route, tool_calls=tool_calls,
                                          stop_reason="static")
        else:
            state = self.loop.run(AgentState(
                question=request.question, session_id=sid,
                tenant_id=request.tenant_id, index_version=self.index_version,
            ))
            base = state.answer or Answer(text=SAFE_FALLBACK_TEXT, confidence=0.0,
                                          trace_id=trace_id, fallback=True)
            ans = AgentAnswer.from_answer(base, turns=state.turn, route=route,
                                          tool_calls=tool_calls, stop_reason=state.stop_reason)

        # 5. 冲突仲裁 (r=检索置信度, g=LLM 自信度)
        ans = self._arbitrate(ans)

        ans.trace_id = trace_id
        self._remember(sid, request, ans.text)
        return ans

    def _arbitrate(self, ans: AgentAnswer) -> AgentAnswer:
        if ans.fallback:
            return ans
        g = self.settings.agent.llm_confidence_default
        verdict = self.arbiter.arbitrate(r=ans.confidence, g=g, verified=ans.turns > 1)
        if verdict.decision == Decision.SAFE_FALLBACK:
            log.info("[arbiter] 硬降级: %s", verdict.reason)
            ans.text = SAFE_FALLBACK_TEXT
            ans.fallback = True
            ans.sources = []
            ans.stop_reason = "arbiter_fallback"
        return ans

    def _maybe_tool(self, question: str):
        import re

        m = re.search(r"([0-9][0-9\s+\-*/×÷().]*[0-9])", question)
        if m:
            expr = m.group(1).replace("×", "*").replace("÷", "/")
            return self.tools.call("calculator", expr=expr)
        m = re.search(r"([A-Za-z0-9]{4,})\s*(订单|状态)?", question)
        if "订单" in question and m:
            return self.tools.call("mock_order_api", order_id=m.group(1))
        return None

    def _remember(self, session_id: str, request: QueryRequest, answer_text: str) -> None:
        if session_id:
            self.short_term.append(session_id, "user", request.question)
            self.short_term.append(session_id, "assistant", answer_text)
        # 长期记忆异步落库 (不阻塞)
        self.long_term.remember(request.tenant_id, session_id or "anon",
                                fact=None, preferences=None)
