"""后检索 (M3.6-M3.7 / FR-2.5, ragmerge §3.4 / §6.2)。

- 递归补父级: 沿层次树向上补父节点摘要, 带衰减系数, max_depth 限制 (防重复爆炸)。
- MMR 去重: 剔除语义冗余, 保证送入 LLM 上下文信息量最大。
- 上下文压缩: 超阈值时截断 (占位, 真实可接 LLMLingua)。
"""

from __future__ import annotations

import math

from rag.interfaces.base import Embedder
from rag.models import ScoredChunk
from rag.text_utils import tokenize


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def mmr_dedup(
    query_vec: list[float],
    candidates: list[ScoredChunk],
    embedder: Embedder,
    top_k: int,
    lambda_mult: float = 0.7,
) -> list[ScoredChunk]:
    """最大边际相关性去重 (ragmerge §3.4)。"""
    if len(candidates) <= 1:
        return candidates[:top_k]
    vecs = {sc.chunk.chunk_id: v for sc, v in zip(candidates, embedder.embed([c.chunk.text for c in candidates]))}
    selected: list[ScoredChunk] = []
    pool = list(candidates)
    while pool and len(selected) < top_k:
        best = None
        best_score = -1e9
        for sc in pool:
            rel = _cosine(query_vec, vecs[sc.chunk.chunk_id])
            div = max(
                (_cosine(vecs[sc.chunk.chunk_id], vecs[s.chunk.chunk_id]) for s in selected),
                default=0.0,
            )
            mmr = lambda_mult * rel - (1 - lambda_mult) * div
            if mmr > best_score:
                best_score, best = mmr, sc
        selected.append(best)
        pool.remove(best)
    return selected


def recursive_parent_expand(
    chunks: list[ScoredChunk],
    node_index: dict,
    decay: float,
    max_depth: int,
) -> list[ScoredChunk]:
    """自底向上递归补父级摘要 (ragmerge §6.2)。

    node_index: {node_id: (title, parent_id)}。补入的父级以标题作为摘要文本,
    分数按 decay 衰减, 去重。
    """
    if max_depth <= 0 or not node_index:
        return chunks
    seen = {sc.chunk.chunk_id for sc in chunks}
    extra: list[ScoredChunk] = []
    for sc in chunks:
        node_id = sc.chunk.node_id
        depth = 0
        score = sc.score
        while depth < max_depth:
            entry = node_index.get(node_id)
            if not entry:
                break
            title, parent_id = entry
            if not parent_id:
                break
            parent_entry = node_index.get(parent_id)
            if not parent_entry:
                break
            score *= decay
            pseudo_id = f"parent::{parent_id}"
            if pseudo_id not in seen and parent_entry[0]:
                from rag.models import Chunk

                extra.append(
                    ScoredChunk(
                        chunk=Chunk(
                            chunk_id=pseudo_id, node_id=parent_id, doc_id=sc.chunk.doc_id,
                            text=f"[章节摘要] {parent_entry[0]}",
                            tenant_id=sc.chunk.tenant_id, index_version=sc.chunk.index_version,
                            metadata={"section_path": parent_entry[0], "is_parent_summary": True},
                        ),
                        score=score, source="recursive",
                    )
                )
                seen.add(pseudo_id)
            node_id = parent_id
            depth += 1
    return chunks + extra


def compress_context(chunks: list[ScoredChunk], max_tokens: int) -> list[ScoredChunk]:
    """条件压缩: 累计 token 超阈值则截断尾部低分块 (占位, 可换 LLMLingua)。"""
    total = 0
    kept: list[ScoredChunk] = []
    for sc in chunks:
        t = len(tokenize(sc.chunk.text))
        if total + t > max_tokens and kept:
            break
        total += t
        kept.append(sc)
    return kept
