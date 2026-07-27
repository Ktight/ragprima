"""Agent 层数据模型 (A0.3)。

对应需求分析-阶段2 第八节。所有模型均为可序列化 pydantic, 便于观测与接口返回。
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from rag.models import Answer, ScoredChunk


class Intent(str, Enum):
    """路由意图。"""

    QA = "qa"  # 纯事实问答 -> 静态 RAG
    SUMMARIZE = "summarize"  # 总结/综述 -> 父块摘要检索
    MULTI_HOP = "multi_hop"  # 多跳推理 -> 环形迭代
    TOOL = "tool"  # 需工具 (计算/外部 API)
    CHITCHAT = "chitchat"  # 闲聊 -> 直接回复


class RouteLayer(str, Enum):
    L1 = "L1"  # 规则
    L2 = "L2"  # 语义
    L3 = "L3"  # LLM 推理
    DEFAULT = "default"  # 回退默认


class RouteDecision(BaseModel):
    intent: Intent = Intent.QA
    need_reasoning: bool = False  # 是否需要环形 Agent
    confidence: float = 0.0
    layer: RouteLayer = RouteLayer.DEFAULT
    reason: str = ""


class Verdict(str, Enum):
    """CRAG 三灯评估。"""

    GREEN = "green"  # 直接可用
    YELLOW = "yellow"  # 补充检索/工具
    RED = "red"  # 重写 Query 再搜


class Evaluation(BaseModel):
    verdict: Verdict = Verdict.GREEN
    confidence: float = 0.0  # 检索质量置信度
    sufficient: bool = True  # Self-RAG: 证据是否充分
    reason: str = ""
    next_query: str | None = None  # 红灯时的改写 query


class ToolCall(BaseModel):
    tool: str
    args: dict = Field(default_factory=dict)
    ok: bool = False
    result: str = ""
    error: str = ""
    elapsed_ms: float = 0.0


class AgentState(BaseModel):
    """环形循环状态。节点读写此对象。"""

    question: str
    session_id: str | None = None
    tenant_id: str = "default"
    index_version: str = ""

    plan: str = ""  # 本轮计划 (查什么)
    current_query: str = ""  # 本轮实际检索 query
    retrieved: list[ScoredChunk] = Field(default_factory=list)  # 累积上下文
    seen_chunk_ids: set[str] = Field(default_factory=set)
    draft: str = ""

    evaluations: list[Evaluation] = Field(default_factory=list)
    tool_calls: list[ToolCall] = Field(default_factory=list)

    turn: int = 0
    prev_confidence: float = -1.0
    confidence: float = 0.0
    last_turn_confidence: float = 0.0  # 本轮检索置信度 (熔断比较用)
    last_added: int = 0  # 本轮新增片段数 (原地踏步检测)
    done: bool = False
    stop_reason: str = ""  # sufficient | max_turns | circuit_break | stall
    answer: Answer | None = None

    model_config = {"arbitrary_types_allowed": True}


class AgentAnswer(BaseModel):
    """Agent 对外返回, 在 Answer 基础上附编排元信息。"""

    text: str
    confidence: float
    sources: list = Field(default_factory=list)
    trace_id: str = "-"
    cached: bool = False
    fallback: bool = False
    turns: int = 0
    route: RouteDecision | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    stop_reason: str = ""

    @classmethod
    def from_answer(
        cls,
        answer: Answer,
        *,
        turns: int = 0,
        route: RouteDecision | None = None,
        tool_calls: list[ToolCall] | None = None,
        stop_reason: str = "",
    ) -> "AgentAnswer":
        return cls(
            text=answer.text,
            confidence=answer.confidence,
            sources=answer.sources,
            trace_id=answer.trace_id,
            cached=answer.cached,
            fallback=answer.fallback,
            turns=turns,
            route=route,
            tool_calls=tool_calls or [],
            stop_reason=stop_reason,
        )
