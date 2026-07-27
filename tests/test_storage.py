"""M2 存储层测试: 向量存储 / BM25 / 元数据版本管理。"""

from __future__ import annotations

from rag.generation.models import MockEmbedder
from rag.models import Chunk, Document, IndexVersion, IndexVersionStatus
from rag.storage import BM25SparseIndex, InMemoryVectorStore, MetadataStore


def _chunk(cid: str, text: str, version="v1", tenant="default") -> Chunk:
    return Chunk(
        chunk_id=cid, node_id="n", doc_id="d", text=text,
        index_version=version, tenant_id=tenant,
    )


def test_vector_store_query_and_filter():
    emb = MockEmbedder()
    store = InMemoryVectorStore()
    chunks = [_chunk("c1", "苹果公司发布新手机"), _chunk("c2", "香蕉和苹果都是水果")]
    store.upsert(chunks, emb.embed([c.text for c in chunks]))
    res = store.query(emb.embed_one("苹果公司手机"), top_n=2)
    assert res and res[0].chunk.chunk_id == "c1"
    assert store.get_chunk("c1") is not None


def test_vector_store_version_isolation_and_delete():
    emb = MockEmbedder()
    store = InMemoryVectorStore()
    a = _chunk("a", "版本一内容", version="v1")
    b = _chunk("b", "版本二内容", version="v2")
    store.upsert([a, b], emb.embed([a.text, b.text]))
    res = store.query(emb.embed_one("版本"), top_n=5, index_version="v1")
    assert {r.chunk.chunk_id for r in res} == {"a"}
    store.delete_version("v1")
    assert store.get_chunk("a") is None
    assert store.get_chunk("b") is not None


def test_bm25_keyword_match():
    idx = BM25SparseIndex()
    idx.add([_chunk("c1", "XQ-2026 型号规格说明"), _chunk("c2", "通用产品介绍")])
    res = idx.query("XQ-2026", top_n=5)
    assert res and res[0].chunk.chunk_id == "c1"


def test_metadata_version_activate_and_rollback(tmp_path):
    ms = MetadataStore(tmp_path / "meta.db")
    ms.save_version(IndexVersion(index_version="v1", status=IndexVersionStatus.ACTIVE))
    ms.save_version(IndexVersion(index_version="v2", status=IndexVersionStatus.STAGED))
    ms.activate_version("v2")
    assert ms.get_active_version().index_version == "v2"
    assert ms.get_version("v1").status == IndexVersionStatus.ROLLBACK
    ms.rollback_to("v1")
    assert ms.get_active_version().index_version == "v1"
    ms.close()


def test_metadata_add_document(tmp_path):
    ms = MetadataStore(tmp_path / "meta.db")
    ms.add_document(Document(doc_id="d1", source_path="a.pdf", format="pdf", index_version="v1"))
    ms.close()
