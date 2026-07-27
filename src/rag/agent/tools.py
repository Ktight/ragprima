"""工具调用安全 (A6, raga1 工具调用)。

- Tool: 统一接口 (name/description/run)。
- ToolRegistry: 注册 + 带超时/重试/异常降级的安全执行。
- 示例工具: calculator (安全表达式求值)、mock_order_api。
工具异常/超时 -> 优雅降级返回失败 ToolCall, 绝不让主链路崩溃 (NFR-A4)。
"""

from __future__ import annotations

import ast
import math
import operator
import re
import time
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from rag.agent.models import ToolCall
from rag.config import Settings
from rag.observability import get_logger

log = get_logger(__name__)


class Tool(ABC):
    name: str = ""
    description: str = ""

    @abstractmethod
    def run(self, **kwargs) -> str: ...


# ---------------------------------------------------------------- 示例工具

_ALLOWED_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.Mod: operator.mod,
}


class CalculatorTool(Tool):
    name = "calculator"
    description = "计算算术表达式, 参数 expr, 如 '3 + 5 * 2'"

    def run(self, expr: str = "", **_) -> str:
        if not expr or len(expr) > 128:
            raise ValueError("表达式为空或过长")
        tree = ast.parse(expr, mode="eval")
        if sum(1 for _node in ast.walk(tree)) > 64:
            raise ValueError("表达式过于复杂")
        result = self._safe_eval(tree.body)
        if not isinstance(result, (int, float)) or not math.isfinite(float(result)):
            raise ValueError("计算结果无效")
        if abs(result) > 1e100:
            raise ValueError("计算结果超出允许范围")
        return str(result)

    def _safe_eval(self, node):  # 仅允许算术, 拒绝任意代码执行
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            if abs(node.value) > 1e12:
                raise ValueError("数值超出允许范围")
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_OPS:
            if isinstance(node.op, ast.Pow):
                exponent = self._safe_eval(node.right)
                if abs(exponent) > 10:
                    raise ValueError("指数超出允许范围")
                return operator.pow(self._safe_eval(node.left), exponent)
            return _ALLOWED_OPS[type(node.op)](
                self._safe_eval(node.left), self._safe_eval(node.right)
            )
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_OPS:
            return _ALLOWED_OPS[type(node.op)](self._safe_eval(node.operand))
        raise ValueError("不支持的表达式")


class MockOrderApiTool(Tool):
    name = "mock_order_api"
    description = "查询订单状态, 参数 order_id"

    def run(self, order_id: str = "", **_) -> str:
        if not re.fullmatch(r"[A-Za-z0-9-]{4,32}", order_id):
            raise ValueError("订单号格式无效")
        return f"订单 {order_id} 状态: 已发货, 预计 3 日内送达。"


# ---------------------------------------------------------------- 注册表


class ToolRegistry:
    def __init__(self, settings: Settings, tools: list[Tool] | None = None):
        self.settings = settings
        self._tools: dict[str, Tool] = {}
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tool")
        for t in tools or [CalculatorTool(), MockOrderApiTool()]:
            self.register(t)

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def call(self, name: str, **args) -> ToolCall:
        """带超时/重试/降级的安全调用。"""
        tool = self._tools.get(name)
        if tool is None:
            return ToolCall(tool=name, args=args, ok=False, error="工具未注册")

        retries = self.settings.agent.tool_retries
        timeout = self.settings.agent.tool_timeout
        last_err = ""
        for attempt in range(retries + 1):
            start = time.perf_counter()
            future = self._executor.submit(tool.run, **args)
            try:
                result = future.result(timeout=timeout)
                result_text = str(result)
                if len(result_text) > 4096:
                    raise ValueError("工具结果超出长度上限")
                elapsed = (time.perf_counter() - start) * 1000
                return ToolCall(tool=name, args=args, ok=True,
                                result=result_text, elapsed_ms=elapsed)
            except FutureTimeout:
                last_err = f"超时(>{timeout}s)"
                future.cancel()
            except Exception as e:  # noqa: BLE001
                last_err = str(e)
            log.warning("工具 %s 第 %d 次失败: %s", name, attempt + 1, last_err)
        return ToolCall(tool=name, args=args, ok=False, error=last_err)
