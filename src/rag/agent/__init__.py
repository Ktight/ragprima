"""Agentic 层 (阶段二)。

在阶段一静态 RAG 链路之上, 提供:
- 三层漏斗路由 (router)
- 跨 Agent 记忆 (memory)
- 环形循环编排 (loop / graph)
- CRAG/Self-RAG 评估器 (evaluator)
- FLARE 迭代检索 (flare)
- 工具调用安全 (tools)
- 冲突仲裁 (arbiter)

全部复用阶段一 Retriever/Generator/Cache, 通过配置开关切换静态 RAG 与 Agentic。
"""

from rag.agent.models import (
    AgentAnswer,
    AgentState,
    Evaluation,
    Intent,
    RouteDecision,
    ToolCall,
    Verdict,
)

__all__ = [
    "AgentAnswer",
    "AgentState",
    "Evaluation",
    "Intent",
    "RouteDecision",
    "ToolCall",
    "Verdict",
]
