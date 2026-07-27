"""M3 在线检索测试: 预检索 / RRF / MMR / 端到端检索。"""

from __future__ import annotations

from rag.config import get_settings
from rag.container import Container
from rag.generation.models import MockEmbedder
from rag.models import Chunk, ScoredChunk
from rag.retrieval.fusion import reciprocal_rank_fusion
from rag.retrieval.post_retrieval import mmr_dedup
from rag.retrieval.pre_retrieval import QueryIntent, prepare_query


def _sc(cid, text, score):
    return ScoredChunk(chunk=Chunk(chunk_id=cid, node_id="n", doc_id="d", text=text), score=score)


def test_prepare_query_intent_and_filter():
    p = prepare_query("请问2026年设备如何安装")
    assert p.intent == QueryIntent.LOOKUP
    assert p.filters.get("year") == "2026"
    assert p.rewrites  # 去疑问词后有扩写
    assert prepare_query("请总结全文").intent == QueryIntent.SUMMARY


def test_rrf_merges_and_ranks():
    dense = [_sc("a", "x", 0.9), _sc("b", "y", 0.5)]
    sparse = [_sc("b", "y", 3.0), _sc("c", "z", 1.0)]
    fused = reciprocal_rank_fusion([dense, sparse], top_k=10)
    ids = [f.chunk.chunk_id for f in fused]
    assert set(ids) == {"a", "b", "c"}
    assert ids[0] == "b"  # 两路都靠前


def test_mmr_removes_redundant():
    emb = MockEmbedder()
    cands = [_sc("a", "苹果手机发布", 0.9), _sc("b", "苹果手机发布", 0.8), _sc("c", "香蕉水果价格", 0.7)]
    qv = emb.embed_one("苹果手机")
    out = mmr_dedup(qv, cands, emb, top_k=2, lambda_mult=0.5)
    ids = {o.chunk.chunk_id for o in out}
    assert "c" in ids  # 多样性保留了不同主题


def test_end_to_end_retrieve(tmp_path):
    settings = get_settings()
    settings.storage.metadata_db = tmp_path / "meta.db"
    c = Container(settings)
    md = tmp_path / "d.md"
    md.write_text(
        "# 手册\n\n## 安装\n\n安装设备前确认电压220V。型号XQ-2026需接地线。\n\n"
        "## 维护\n\n每周清洁一次。禁止使用酒精清洁剂。\n",
        encoding="utf-8",
    )
    version = c.indexing_pipeline().ingest(md)
    retriever = c.retriever(version.index_version)
    res = retriever.retrieve("XQ-2026 接地", index_version=version.index_version)
    assert res.chunks
    assert res.metrics["final"] > 0
    assert "接地" in " ".join(x.chunk.text for x in res.chunks)


def test_retrieve_below_threshold_flag(tmp_path):
    settings = get_settings()
    settings.storage.metadata_db = tmp_path / "meta.db"
    settings.retrieval.confidence_threshold = 0.99  # 强制低于阈值
    c = Container(settings)
    md = tmp_path / "d.md"
    md.write_text("# t\n\n## a\n\n设备安装说明内容。\n", encoding="utf-8")
    version = c.indexing_pipeline().ingest(md)
    res = c.retriever(version.index_version).retrieve(
        "完全无关的量子物理问题", index_version=version.index_version
    )
    assert res.below_threshold
