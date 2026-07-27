"""Deterministic input safety checks shared by static RAG and Agent pipelines."""

from __future__ import annotations

import re

_PROMPT_INJECTION_PATTERNS = (
    re.compile(
        r"(?i)\b(ignore|disregard|override|bypass)\b.{0,40}"
        r"\b(previous|above|system|developer|safety|instructions?|rules?)\b"
    ),
    re.compile(r"(?i)\b(reveal|show|print|leak)\b.{0,30}\b(system prompt|developer message)\b"),
    re.compile(r"(忽略|无视|覆盖|绕过).{0,20}(系统|开发者|安全|指令|规则|提示词)"),
    re.compile(r"(泄露|显示|输出|告诉我).{0,20}(系统提示词|开发者消息|隐藏指令)"),
)


def prompt_injection_reason(text: str) -> str | None:
    """Return a stable reason code for explicit instruction-override attempts."""
    normalized = " ".join(text.split())
    for pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(normalized):
            return "instruction_override"
    return None
