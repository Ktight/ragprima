"""RRF 倒数排名融合 (M3.3 / FR-2.2, ragmerge §3.2)。

将密集(语义)与稀疏(关键词)多路召回结果按倒数排名融合成统一候选列表,
解决 '语义懂但缺词' 与 '有词但不懂意' 的互补问题。
"""

from __future__ import annotations

from rag.models import ScoredChunk


def reciprocal_rank_fusion(
    result_lists: list[list[ScoredChunk]],
    top_k: int,
    k: int = 60,
) -> list[ScoredChunk]:
    scores: dict[str, float] = {}
    chunks: dict[str, ScoredChunk] = {}
    for results in result_lists:
        for rank, sc in enumerate(results):
            cid = sc.chunk.chunk_id
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank + 1)
            chunks[cid] = sc
    fused = [
        ScoredChunk(chunk=chunks[cid].chunk, score=score, source="rrf")
        for cid, score in scores.items()
    ]
    fused.sort(key=lambda s: s.score, reverse=True)
    return fused[:top_k]
