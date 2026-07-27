"""Prompt 构建 (M4.1)。

系统指令作为固定常量前缀 (为阶段五前缀缓存/KV 缓存打基础: 前缀完全一致才可命中)。
上下文块编号注入, 便于 LLM 引用与后续溯源对齐。
"""

from __future__ import annotations

from rag.models import ScoredChunk

SYSTEM_PROMPT = (
    "你是严谨的领域知识助手。必须严格依据【上下文】回答，"
    "禁止编造上下文之外的信息。回答需可溯源。"
    "若上下文不足以回答，直接回复：根据资料无法确定答案。"
)


def build_prompt(question: str, chunks: list[ScoredChunk]) -> str:
    lines = ["【上下文】"]
    for i, sc in enumerate(chunks, start=1):
        path = sc.chunk.metadata.get("section_path", "")
        prefix = f"[{i}]" + (f"（{path}）" if path else "")
        lines.append(f"{prefix} {sc.chunk.text}")
    lines.append("")
    lines.append(f"【问题】{question}")
    lines.append("请基于上述上下文作答，并在句末用 [编号] 标注依据。")
    return "\n".join(lines)
