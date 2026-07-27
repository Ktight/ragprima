"""元数据与索引版本存储 (M2.4 / FR-1.7 索引版本管理)。

SQLite 持久化 Document / IndexVersion, 支持:
- 版本状态切换 (staged -> active)
- 一键回滚 (active 回退到上一个/指定版本)
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from rag.models import Document, IndexVersion, IndexVersionStatus, Node


class MetadataStore:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                doc_id TEXT PRIMARY KEY,
                source_path TEXT,
                format TEXT,
                title TEXT,
                tenant_id TEXT,
                index_version TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS index_versions (
                index_version TEXT PRIMARY KEY,
                status TEXT,
                doc_count INTEGER,
                chunk_count INTEGER,
                checksum TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS nodes (
                node_id TEXT PRIMARY KEY,
                doc_id TEXT,
                parent_id TEXT,
                level TEXT,
                title TEXT,
                index_version TEXT
            );
            """
        )
        self._conn.commit()

    # ---- documents
    def add_document(self, doc: Document) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?,?,?)",
            (
                doc.doc_id,
                doc.source_path,
                doc.format,
                doc.title,
                doc.tenant_id,
                doc.index_version,
                doc.created_at.isoformat(),
            ),
        )
        self._conn.commit()

    # ---- nodes (层次树, 供递归补父级)
    def add_nodes(self, nodes: list[Node], index_version: str) -> None:
        self._conn.executemany(
            "INSERT OR REPLACE INTO nodes VALUES (?,?,?,?,?,?)",
            [
                (n.node_id, n.doc_id, n.parent_id, n.level.value, n.title, index_version)
                for n in nodes
            ],
        )
        self._conn.commit()

    def node_index(self, index_version: str) -> dict[str, tuple[str, str | None]]:
        """返回 {node_id: (title, parent_id)}, 供 Retriever 递归补父级。"""
        rows = self._conn.execute(
            "SELECT node_id, title, parent_id FROM nodes WHERE index_version=?",
            (index_version,),
        ).fetchall()
        return {r["node_id"]: (r["title"], r["parent_id"]) for r in rows}

    # ---- versions
    def save_version(self, version: IndexVersion) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO index_versions VALUES (?,?,?,?,?,?)",
            (
                version.index_version,
                version.status.value,
                version.doc_count,
                version.chunk_count,
                version.checksum,
                version.created_at.isoformat(),
            ),
        )
        self._conn.commit()

    def get_version(self, index_version: str) -> IndexVersion | None:
        row = self._conn.execute(
            "SELECT * FROM index_versions WHERE index_version=?", (index_version,)
        ).fetchone()
        return self._row_to_version(row) if row else None

    def list_versions(self) -> list[IndexVersion]:
        rows = self._conn.execute(
            "SELECT * FROM index_versions ORDER BY created_at DESC"
        ).fetchall()
        return [self._row_to_version(r) for r in rows]

    def get_active_version(self) -> IndexVersion | None:
        row = self._conn.execute(
            "SELECT * FROM index_versions WHERE status=? ORDER BY created_at DESC",
            (IndexVersionStatus.ACTIVE.value,),
        ).fetchone()
        return self._row_to_version(row) if row else None

    def activate_version(self, index_version: str) -> None:
        """将指定版本置为 active, 其余 active 版本降级为 rollback。"""
        cur = self._conn.execute(
            "SELECT index_version FROM index_versions WHERE index_version=?",
            (index_version,),
        ).fetchone()
        if not cur:
            raise ValueError(f"版本不存在: {index_version}")
        self._conn.execute(
            "UPDATE index_versions SET status=? WHERE status=?",
            (IndexVersionStatus.ROLLBACK.value, IndexVersionStatus.ACTIVE.value),
        )
        self._conn.execute(
            "UPDATE index_versions SET status=? WHERE index_version=?",
            (IndexVersionStatus.ACTIVE.value, index_version),
        )
        self._conn.commit()

    def rollback_to(self, index_version: str) -> None:
        """一键回滚: 等价于把旧版本重新激活 (FR-1.7 / 3.4 索引回滚)。"""
        self.activate_version(index_version)

    @staticmethod
    def _row_to_version(row: sqlite3.Row) -> IndexVersion:
        return IndexVersion(
            index_version=row["index_version"],
            status=IndexVersionStatus(row["status"]),
            doc_count=row["doc_count"],
            chunk_count=row["chunk_count"],
            checksum=row["checksum"],
        )

    def close(self) -> None:
        self._conn.close()
