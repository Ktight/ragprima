"""环形循环编排 (A2, ragmerge §5 / rag5 CRAG+Self-RAG)。

Plan → Act(检索) → Observe(CRAG/Self-RAG 评估) → Re-plan(是否再来一轮)。
护栏 (NFR-A3):
- max_turns <= 3
- 熔断: 本轮置信度 < 上轮 -> 立即退出 (防越查越偏)
- 原地踏步: 新一轮检索与旧结果 chunk 高度重合 -> 终止
- recursion_limit: 状态机层兜底
终止后复用阶段一 Generator 生成带溯源答案 (安全通道保底)。
"""

from __future__ import annotations

from rag.agent.evaluator import Evaluator
from rag.agent.graph import END, StateGraph
from rag.agent.models import AgentState, Verdict
from rag.config import Settings
from rag.generation.generator import Generator
from rag.models import ScoredChunk
from rag.observability import get_logger
from rag.retrieval.pre_retrieval import prepare_query
from rag.retrieval.retriever import RetrievalResult, Retriever

log = get_logger(__name__)

PLAN, ACT, OBSERVE = "plan", "act", "observe"


class AgentLoop:
    def __init__(
        self,
        settings: Settings,
        retriever: Retriever,
        evaluator: Evaluator,
        generator: Generator,
        index_version: str,
    ):
        self.settings = settings
        self.retriever = retriever
        self.evaluator = evaluator
        self.generator = generator
        self.index_version = index_version
        self._graph = self._build_graph()

    def _build_graph(self) -> StateGraph[AgentState]:
        g: StateGraph[AgentState] = StateGraph(
            recursion_limit=self.settings.agent.recursion_limit
        )
        g.add_node(PLAN, self._plan)
        g.add_node(ACT, self._act)
        g.add_node(OBSERVE, self._observe)
        g.set_entry(PLAN)
        g.add_edge(PLAN, ACT)
        g.add_edge(ACT, OBSERVE)
        g.add_conditional_edges(OBSERVE, self._route_after_observe)
        return g

    def run(self, state: AgentState) -> AgentState:
        state.index_version = self.index_version
        if not state.current_query:
            state.current_query = state.question
        state = self._graph.run(state)
        # 终止 -> 生成 (复用阶段一 Generator + 强制溯源 + 安全通道)
        retrieval = RetrievalResult(
            chunks=state.retrieved,
            confidence=state.confidence,
            prepared=prepare_query(state.question),
            below_threshold=(state.confidence < self.settings.retrieval.confidence_threshold),
        )
        answer = self.generator.generate(state.question, retrieval)
        state.answer = answer
        return state

    # ---- 节点

    def _plan(self, state: AgentState) -> AgentState:
        state.turn += 1
        state.plan = f"第{state.turn}轮: 检索 '{state.current_query}'"
        log.info("[agent] %s", state.plan)
        return state

    def _act(self, state: AgentState) -> AgentState:
        result = self.retriever.retrieve(
            state.current_query,
            tenant_id=state.tenant_id,
            index_version=self.index_version,
        )
        # 累积去重合并新片段
        added = 0
        for sc in result.chunks:
            if sc.chunk.chunk_id not in state.seen_chunk_ids:
                state.seen_chunk_ids.add(sc.chunk.chunk_id)
                state.retrieved.append(sc)
                added += 1
        state.retrieved = self._top(state.retrieved)
        state.prev_confidence = state.confidence
        state.confidence = max(state.confidence, result.confidence)
        state.last_added = added
        state.last_turn_confidence = result.confidence
        return state

    def _observe(self, state: AgentState) -> AgentState:
        ev = self.evaluator.evaluate(state.question, state.retrieved)
        state.evaluations.append(ev)
        log.info("[agent] observe verdict=%s conf=%.3f sufficient=%s",
                 ev.verdict.value, ev.confidence, ev.sufficient)
        if ev.next_query:
            state.current_query = ev.next_query
        return state

    # ---- 条件路由 (护栏集中于此)

    def _route_after_observe(self, state: AgentState) -> str:
        ev = state.evaluations[-1]
        last_conf = state.last_turn_confidence
        last_added = state.last_added

        # 1. 证据充分 (绿灯) -> 结束
        if ev.verdict == Verdict.GREEN and ev.sufficient:
            state.done, state.stop_reason = True, "sufficient"
            return END
        # 2. max_turns 护栏
        if state.turn >= self.settings.agent.max_turns:
            state.done, state.stop_reason = True, "max_turns"
            return END
        # 3. 熔断: 本轮检索置信度低于上一轮 (且已有历史) -> 越查越偏, 退出
        if state.turn > 1 and last_conf < state.prev_confidence - 1e-9:
            state.done, state.stop_reason = True, "circuit_break"
            log.warning("[agent] 熔断: 本轮 %.3f < 上轮 %.3f", last_conf, state.prev_confidence)
            return END
        # 4. 原地踏步: 新一轮没带来新片段 -> 无效循环, 退出
        if state.turn > 1 and last_added == 0:
            state.done, state.stop_reason = True, "stall"
            return END
        # 否则再来一轮
        return PLAN

    def _top(self, chunks: list[ScoredChunk]) -> list[ScoredChunk]:
        k = self.settings.retrieval.rerank_top_k + 2
        return sorted(chunks, key=lambda s: s.score, reverse=True)[:k]
