"""层次索引树构建 (M1.2 / FR-1.2, ragmerge §2.1)。

将解析块的标题层级还原为 篇->章->节->段 父子树, 记录 node_id/parent_id/level,
为后检索的递归补父级 (M3.6) 提供结构基础。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from rag.indexing.parser import ParsedDocument
from rag.models import Node, NodeLevel

_LEVEL_MAP = {1: NodeLevel.BOOK, 2: NodeLevel.CHAPTER, 3: NodeLevel.SECTION}


def _level_for(heading_level: int) -> NodeLevel:
    return _LEVEL_MAP.get(heading_level, NodeLevel.SECTION)


@dataclass
class HierNode:
    node: Node
    text_blocks: list[str] = field(default_factory=list)  # 该节点下的正文段落


def build_hierarchy(doc_id: str, parsed: ParsedDocument) -> list[HierNode]:
    """返回节点列表 (含 root)。正文挂到最近的标题节点; 无标题则挂到 root。"""
    root_id = f"{doc_id}:root"
    root = HierNode(
        Node(node_id=root_id, doc_id=doc_id, parent_id=None, level=NodeLevel.BOOK,
             title=parsed.title, order=0)
    )
    nodes: list[HierNode] = [root]
    # 栈: (heading_level, node_id) 维护当前父链
    stack: list[tuple[int, str]] = [(0, root_id)]
    order = 0

    for block in parsed.blocks:
        if block.heading_level > 0:
            while len(stack) > 1 and stack[-1][0] >= block.heading_level:
                stack.pop()
            parent_id = stack[-1][1]
            node_id = f"{doc_id}:{uuid.uuid4().hex[:8]}"
            order += 1
            nodes.append(
                HierNode(
                    Node(node_id=node_id, doc_id=doc_id, parent_id=parent_id,
                         level=_level_for(block.heading_level), title=block.text, order=order)
                )
            )
            stack.append((block.heading_level, node_id))
        else:
            current_id = stack[-1][1]
            current = next(n for n in nodes if n.node.node_id == current_id)
            current.text_blocks.append(block.text)
    return nodes


def section_path(nodes: list[HierNode], node_id: str) -> str:
    """回溯父链拼出章节路径, 供溯源展示 (如 '篇 > 章 > 节')。"""
    by_id = {n.node.node_id: n.node for n in nodes}
    parts: list[str] = []
    cur = by_id.get(node_id)
    while cur is not None:
        if cur.title:
            parts.append(cur.title)
        cur = by_id.get(cur.parent_id) if cur.parent_id else None
    return " > ".join(reversed(parts))
