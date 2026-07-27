"""智能分块 (M1.3 / FR-1.3, ragmerge §2.2)。

滑动窗口切块 (字符近似 token), 块间设 Overlap 防边界语义断裂。
按节点内正文合并后切分, 保留 node 归属用于层次/溯源。
"""

from __future__ import annotations

import re
import uuid

from rag.indexing.hierarchy import HierNode, section_path
from rag.models import Chunk

_SENT_SPLIT = re.compile(r"(?<=[。！？.!?])")


def _approx_tokens(text: str) -> int:
    """粗略 token 估计: 中文按字, 英文按空格词。"""
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z0-9]+", text))
    return cjk + latin


def chunk_document(
    doc_id: str,
    nodes: list[HierNode],
    chunk_size: int,
    overlap_ratio: float,
    tenant_id: str,
    index_version: str,
    source_path: str,
) -> list[Chunk]:
    overlap = int(chunk_size * overlap_ratio)
    chunks: list[Chunk] = []
    for hn in nodes:
        if not hn.text_blocks:
            continue
        text = " ".join(hn.text_blocks)
        path = section_path(nodes, hn.node.node_id)
        for piece in _sliding_window(text, chunk_size, overlap):
            chunk_id = f"{doc_id}:{uuid.uuid4().hex[:10]}"
            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    node_id=hn.node.node_id,
                    doc_id=doc_id,
                    text=piece,
                    tenant_id=tenant_id,
                    index_version=index_version,
                    metadata={
                        "section_path": path,
                        "source_path": source_path,
                    },
                )
            )
    return chunks


def _sliding_window(text: str, chunk_size: int, overlap: int) -> list[str]:
    """按句子聚合到 ~chunk_size token, 相邻块保留 overlap token 的尾部句子。"""
    sentences = [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]
    if not sentences:
        return []
    chunks: list[str] = []
    cur: list[str] = []
    cur_tokens = 0
    for sent in sentences:
        st = _approx_tokens(sent)
        if cur and cur_tokens + st > chunk_size:
            chunks.append(" ".join(cur))
            cur, cur_tokens = _carry_overlap(cur, overlap)
        cur.append(sent)
        cur_tokens += st
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def _carry_overlap(sentences: list[str], overlap: int) -> tuple[list[str], int]:
    carried: list[str] = []
    total = 0
    for sent in reversed(sentences):
        st = _approx_tokens(sent)
        if total + st > overlap and carried:
            break
        carried.insert(0, sent)
        total += st
    return carried, total
