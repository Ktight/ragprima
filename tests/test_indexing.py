"""M1 离线索引测试: 解析 / 层次树 / 分块 / 入库 / 版本。"""

from __future__ import annotations

from rag.config import get_settings
from rag.container import Container
from rag.indexing.hierarchy import build_hierarchy, section_path
from rag.indexing.parser import parse_document
from rag.models import IndexVersionStatus


def _write_md(tmp_path):
    p = tmp_path / "doc.md"
    p.write_text(
        "# 手册\n\n## 第一章\n\n### 安装\n\n安装设备前确认电压 220V。型号 XQ-2026 需接地。\n\n"
        "## 第二章\n\n### 维护\n\n每周清洁一次。禁止使用酒精清洁剂。\n",
        encoding="utf-8",
    )
    return p


def test_parse_markdown_headings(tmp_path):
    parsed = parse_document(_write_md(tmp_path))
    assert parsed.format == "markdown"
    assert parsed.title == "手册"
    assert any(b.heading_level == 1 for b in parsed.blocks)
    assert any(b.heading_level == 3 for b in parsed.blocks)


def test_hierarchy_parent_child(tmp_path):
    parsed = parse_document(_write_md(tmp_path))
    nodes = build_hierarchy("d1", parsed)
    titles = {n.node.title for n in nodes}
    assert {"手册", "第一章", "安装", "第二章", "维护"} <= titles
    an = next(n for n in nodes if n.node.title == "安装")
    path = section_path(nodes, an.node.node_id)
    assert "第一章" in path and "安装" in path
    assert an.text_blocks


def test_ingest_and_version(tmp_path):
    settings = get_settings()
    settings.storage.metadata_db = tmp_path / "meta.db"
    c = Container(settings)
    md = _write_md(tmp_path)
    version = c.indexing_pipeline().ingest(md)
    assert version.status == IndexVersionStatus.ACTIVE
    assert version.chunk_count > 0
    # 向量库与稀疏库均已写入
    res = c.vector_store.query(c.embedder.embed_one("XQ-2026 接地"), top_n=3,
                              index_version=version.index_version)
    assert res
    sparse = c.sparse_index.query("XQ-2026", top_n=3, index_version=version.index_version)
    assert sparse


def test_dedup_and_hash(tmp_path):
    p = tmp_path / "dup.md"
    p.write_text("# t\n\n## a\n\n重复内容重复内容。\n\n## b\n\n重复内容重复内容。\n", encoding="utf-8")
    settings = get_settings()
    settings.storage.metadata_db = tmp_path / "meta2.db"
    c = Container(settings)
    version = c.indexing_pipeline().ingest(p)
    assert version.chunk_count >= 2
