"""轻量状态机 (A0.4)。

无第三方依赖的有向图执行器, 心智对齐 LangGraph:
- add_node(name, fn): fn(state) -> state
- add_edge(a, b) / add_conditional_edges(a, router): router(state) -> next_name
- END 为终止节点
- recursion_limit 防止无限循环 (环形护栏 NFR-A3)

阶段三可替换为真实 LangGraph, 接口保持一致。
"""

from __future__ import annotations

from typing import Callable, Generic, TypeVar

from rag.observability import get_logger

log = get_logger(__name__)

END = "__end__"

S = TypeVar("S")
NodeFn = Callable[[S], S]
RouterFn = Callable[[S], str]


class StateGraph(Generic[S]):
    def __init__(self, recursion_limit: int = 25):
        self._nodes: dict[str, NodeFn] = {}
        self._edges: dict[str, str] = {}
        self._cond: dict[str, RouterFn] = {}
        self._entry: str | None = None
        self.recursion_limit = recursion_limit

    def add_node(self, name: str, fn: NodeFn) -> "StateGraph[S]":
        if name in (END,):
            raise ValueError(f"节点名保留: {name}")
        self._nodes[name] = fn
        return self

    def set_entry(self, name: str) -> "StateGraph[S]":
        self._entry = name
        return self

    def add_edge(self, src: str, dst: str) -> "StateGraph[S]":
        self._edges[src] = dst
        return self

    def add_conditional_edges(self, src: str, router: RouterFn) -> "StateGraph[S]":
        self._cond[src] = router
        return self

    def _next(self, current: str, state: S) -> str:
        if current in self._cond:
            return self._cond[current](state)
        return self._edges.get(current, END)

    def run(self, state: S) -> S:
        if self._entry is None:
            raise ValueError("未设置入口节点")
        current = self._entry
        steps = 0
        while current != END:
            if steps >= self.recursion_limit:
                log.warning("状态机达到 recursion_limit=%d, 强制终止", self.recursion_limit)
                break
            fn = self._nodes.get(current)
            if fn is None:
                raise KeyError(f"未知节点: {current}")
            state = fn(state)
            current = self._next(current, state)
            steps += 1
        return state
