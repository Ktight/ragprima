"""结构化日志与 TraceId 贯穿工具 (M0.4)。

每次请求生成 trace_id 并通过 contextvar 贯穿全链路日志，
为阶段三跨语言全链路追踪 (Java 网关 TraceId 透传) 打基础。
"""

from __future__ import annotations

import contextvars
import logging
import uuid
from contextlib import contextmanager
from typing import Iterator

_trace_id: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="-")

_CONFIGURED = False


class _TraceFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = _trace_id.get()
        return True


def _configure_root(level: str = "INFO") -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return
    handler = logging.StreamHandler()
    handler.addFilter(_TraceFilter())
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] [trace=%(trace_id)s] %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    _CONFIGURED = True


def get_logger(name: str, level: str = "INFO") -> logging.Logger:
    """获取带 TraceId 注入的 logger。"""
    _configure_root(level)
    return logging.getLogger(name)


def new_trace_id() -> str:
    """生成新的 trace_id。"""
    return uuid.uuid4().hex[:16]


def set_trace_id(trace_id: str) -> None:
    """设置当前上下文的 trace_id (如 Java 网关透传进来时)。"""
    _trace_id.set(trace_id)


def get_trace_id() -> str:
    return _trace_id.get()


@contextmanager
def trace_context(trace_id: str | None = None) -> Iterator[str]:
    """进入一个带 trace_id 的上下文, 退出时恢复。"""
    current = _trace_id.get()
    tid = trace_id or (current if current != "-" else new_trace_id())
    token = _trace_id.set(tid)
    try:
        yield tid
    finally:
        _trace_id.reset(token)
