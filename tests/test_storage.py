"""M2 存储层测试: 向量存储 / BM25 / 元数据版本管理。"""

from __future__ import annotations

import sqlite3

import pytest

from rag.config import Settings
from rag.container import Container
from rag.generation.models import MockEmbedder
from rag.models import Chunk, Document, IndexVersion, IndexVersionStatus
from rag.storage import (
    BM25SparseIndex,
    InMemoryVectorStore,
    MetadataStore,
    SQLiteSparseIndex,
    SQLiteVectorStore,
)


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


def test_sqlite_vector_and_sparse_survive_restart(tmp_path):
    emb = MockEmbedder()
    chunk = _chunk("persisted", "XQ-2026 持久化索引", tenant="tenant-a")
    other = _chunk("other", "XQ-2026 其它租户", tenant="tenant-b")
    vector_path = tmp_path / "vectors.db"
    sparse_path = tmp_path / "sparse.db"

    vectors = SQLiteVectorStore(vector_path)
    sparse = SQLiteSparseIndex(sparse_path)
    vectors.upsert([chunk, other], emb.embed([chunk.text, other.text]))
    sparse.add([chunk, other])
    vectors.close()
    sparse.close()

    vectors = SQLiteVectorStore(vector_path)
    sparse = SQLiteSparseIndex(sparse_path)
    dense = vectors.query(emb.embed_one("XQ-2026"), 3, tenant_id="tenant-a")
    keyword = sparse.query("XQ-2026", 3, tenant_id="tenant-a")
    assert [item.chunk.chunk_id for item in dense] == ["persisted"]
    assert [item.chunk.chunk_id for item in keyword] == ["persisted"]
    vectors.close()
    sparse.close()


def test_active_versions_are_isolated_per_tenant(tmp_path):
    ms = MetadataStore(tmp_path / "meta.db")
    ms.save_version(IndexVersion(index_version="a1", tenant_id="tenant-a"))
    ms.save_version(IndexVersion(index_version="b1", tenant_id="tenant-b"))
    ms.activate_version("a1", "tenant-a")
    ms.activate_version("b1", "tenant-b")

    assert ms.get_active_version("tenant-a").index_version == "a1"
    assert ms.get_active_version("tenant-b").index_version == "b1"

    ms.save_version(IndexVersion(index_version="a2", tenant_id="tenant-a"))
    ms.activate_version("a2", "tenant-a")
    assert ms.get_active_version("tenant-a").index_version == "a2"
    assert ms.get_active_version("tenant-b").index_version == "b1"
    ms.close()


def test_container_restart_and_version_delete_are_consistent(tmp_path):
    settings = Settings()
    settings.storage.metadata_db = tmp_path / "meta.db"
    document = tmp_path / "doc.md"
    document.write_text("# 手册\n\n## 型号\n\nXQ-2026 必须接地。\n", encoding="utf-8")

    first = Container(settings)
    old_version = first.indexing_pipeline().ingest(document, tenant_id="tenant-a")
    new_version = first.indexing_pipeline().ingest(document, tenant_id="tenant-a")
    first.close()

    restarted = Container(settings)
    active = restarted.metadata_store.get_active_version("tenant-a")
    assert active is not None and active.index_version == new_version.index_version
    assert restarted.vector_store.query(
        restarted.embedder.embed_one("XQ-2026"),
        3,
        tenant_id="tenant-a",
        index_version=active.index_version,
    )
    assert restarted.sparse_index.query(
        "XQ-2026",
        3,
        tenant_id="tenant-a",
        index_version=active.index_version,
    )

    restarted.indexing_pipeline().delete_version(
        old_version.index_version, tenant_id="tenant-a"
    )
    assert restarted.metadata_store.get_version(old_version.index_version) is None
    assert not restarted.vector_store.query(
        restarted.embedder.embed_one("XQ-2026"),
        3,
        tenant_id="tenant-a",
        index_version=old_version.index_version,
    )
    assert not restarted.sparse_index.query(
        "XQ-2026",
        3,
        tenant_id="tenant-a",
        index_version=old_version.index_version,
    )
    with pytest.raises(ValueError, match="active"):
        restarted.indexing_pipeline().delete_version(
            new_version.index_version, tenant_id="tenant-a"
        )
    restarted.close()


def test_failed_index_write_removes_partial_persistent_data(tmp_path, monkeypatch):
    settings = Settings()
    settings.storage.metadata_db = tmp_path / "meta.db"
    document = tmp_path / "doc.md"
    document.write_text("# 手册\n\n## 型号\n\nXQ-2026 必须接地。\n", encoding="utf-8")
    container = Container(settings)

    def fail_sparse_write(_chunks):
        raise RuntimeError("injected sparse failure")

    monkeypatch.setattr(container.sparse_index, "add", fail_sparse_write)
    with pytest.raises(RuntimeError, match="injected"):
        container.indexing_pipeline().ingest(document, tenant_id="tenant-a")

    assert container.metadata_store.list_versions("tenant-a") == []
    assert not container.vector_store.query(
        container.embedder.embed_one("XQ-2026"), 5, tenant_id="tenant-a"
    )
    container.close()


def test_metadata_migrates_legacy_version_schema(tmp_path):
    db_path = tmp_path / "legacy.db"
    connection = sqlite3.connect(db_path)
    connection.execute(
        """
        CREATE TABLE index_versions (
            index_version TEXT PRIMARY KEY,
            status TEXT,
            doc_count INTEGER,
            chunk_count INTEGER,
            checksum TEXT,
            created_at TEXT
        )
        """
    )
    connection.execute(
        "INSERT INTO index_versions VALUES (?,?,?,?,?,?)",
        ("legacy", "active", 1, 2, "sum", "2026-01-01T00:00:00+00:00"),
    )
    connection.commit()
    connection.close()

    migrated = MetadataStore(db_path)
    active = migrated.get_active_version("default")
    assert active is not None
    assert active.index_version == "legacy"
    assert active.tenant_id == "default"
    migrated.close()
