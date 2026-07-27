"""元数据与索引版本存储 (M2.4 / FR-1.7 索引版本管理)。

SQLite 持久化 Document / IndexVersion, 支持:
- 版本状态切换 (staged -> active)
- 一键回滚 (active 回退到上一个/指定版本)
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from rag.models import Document, IndexVersion, IndexVersionStatus, Node


class MetadataStore:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.RLock()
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
                tenant_id TEXT NOT NULL DEFAULT 'default',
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
        columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(index_versions)").fetchall()
        }
        if "tenant_id" not in columns:
            self._conn.execute(
                "ALTER TABLE index_versions "
                "ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'"
            )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_versions_tenant_status "
            "ON index_versions(tenant_id, status, created_at)"
        )
        self._conn.commit()

    # ---- documents
    def add_document(self, doc: Document) -> None:
        with self._lock, self._conn:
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

    # ---- nodes (层次树, 供递归补父级)
    def add_nodes(self, nodes: list[Node], index_version: str) -> None:
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT OR REPLACE INTO nodes VALUES (?,?,?,?,?,?)",
                [
                    (
                        n.node_id,
                        n.doc_id,
                        n.parent_id,
                        n.level.value,
                        n.title,
                        index_version,
                    )
                    for n in nodes
                ],
            )

    def node_index(self, index_version: str) -> dict[str, tuple[str, str | None]]:
        """返回 {node_id: (title, parent_id)}, 供 Retriever 递归补父级。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT node_id, title, parent_id FROM nodes WHERE index_version=?",
                (index_version,),
            ).fetchall()
        return {r["node_id"]: (r["title"], r["parent_id"]) for r in rows}

    # ---- versions
    def save_version(self, version: IndexVersion) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO index_versions
                (index_version, tenant_id, status, doc_count, chunk_count, checksum, created_at)
                VALUES (?,?,?,?,?,?,?)
                """,
                (
                    version.index_version,
                    version.tenant_id,
                    version.status.value,
                    version.doc_count,
                    version.chunk_count,
                    version.checksum,
                    version.created_at.isoformat(),
                ),
            )

    def save_index(
        self,
        version: IndexVersion,
        documents: list[Document],
        nodes: list[Node],
    ) -> None:
        """Persist a complete staged index metadata set in one transaction."""
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO index_versions
                (index_version, tenant_id, status, doc_count, chunk_count, checksum, created_at)
                VALUES (?,?,?,?,?,?,?)
                """,
                (
                    version.index_version,
                    version.tenant_id,
                    version.status.value,
                    version.doc_count,
                    version.chunk_count,
                    version.checksum,
                    version.created_at.isoformat(),
                ),
            )
            self._conn.executemany(
                "INSERT OR REPLACE INTO documents VALUES (?,?,?,?,?,?,?)",
                [
                    (
                        doc.doc_id,
                        doc.source_path,
                        doc.format,
                        doc.title,
                        doc.tenant_id,
                        doc.index_version,
                        doc.created_at.isoformat(),
                    )
                    for doc in documents
                ],
            )
            self._conn.executemany(
                "INSERT OR REPLACE INTO nodes VALUES (?,?,?,?,?,?)",
                [
                    (
                        node.node_id,
                        node.doc_id,
                        node.parent_id,
                        node.level.value,
                        node.title,
                        version.index_version,
                    )
                    for node in nodes
                ],
            )

    def get_version(self, index_version: str) -> IndexVersion | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM index_versions WHERE index_version=?", (index_version,)
            ).fetchone()
        return self._row_to_version(row) if row else None

    def list_versions(self, tenant_id: str | None = None) -> list[IndexVersion]:
        if tenant_id is None:
            with self._lock:
                rows = self._conn.execute(
                    "SELECT * FROM index_versions ORDER BY created_at DESC"
                ).fetchall()
        else:
            with self._lock:
                rows = self._conn.execute(
                    """
                    SELECT * FROM index_versions
                    WHERE tenant_id=? ORDER BY created_at DESC
                    """,
                    (tenant_id,),
                ).fetchall()
        return [self._row_to_version(r) for r in rows]

    def get_active_version(self, tenant_id: str = "default") -> IndexVersion | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM index_versions
                WHERE tenant_id=? AND status=?
                ORDER BY created_at DESC
                """,
                (tenant_id, IndexVersionStatus.ACTIVE.value),
            ).fetchone()
        return self._row_to_version(row) if row else None

    def activate_version(self, index_version: str, tenant_id: str | None = None) -> None:
        """将指定版本置为 active, 其余 active 版本降级为 rollback。"""
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                SELECT index_version, tenant_id
                FROM index_versions WHERE index_version=?
                """,
                (index_version,),
            ).fetchone()
            if not cur:
                raise ValueError(f"版本不存在: {index_version}")
            version_tenant = cur["tenant_id"]
            if tenant_id is not None and tenant_id != version_tenant:
                raise ValueError("版本不属于指定租户")
            self._conn.execute(
                "UPDATE index_versions SET status=? WHERE tenant_id=? AND status=?",
                (
                    IndexVersionStatus.ROLLBACK.value,
                    version_tenant,
                    IndexVersionStatus.ACTIVE.value,
                ),
            )
            self._conn.execute(
                "UPDATE index_versions SET status=? WHERE index_version=?",
                (IndexVersionStatus.ACTIVE.value, index_version),
            )

    def rollback_to(self, index_version: str, tenant_id: str | None = None) -> None:
        """一键回滚: 等价于把旧版本重新激活 (FR-1.7 / 3.4 索引回滚)。"""
        self.activate_version(index_version, tenant_id)

    def delete_version(self, index_version: str, tenant_id: str | None = None) -> None:
        version = self.get_version(index_version)
        if version is None:
            return
        if tenant_id is not None and version.tenant_id != tenant_id:
            raise ValueError("版本不属于指定租户")
        if version.status == IndexVersionStatus.ACTIVE:
            raise ValueError("不能删除 active 版本，请先激活或回滚到其它版本")
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM nodes WHERE index_version=?", (index_version,)
            )
            self._conn.execute(
                "DELETE FROM documents WHERE index_version=?", (index_version,)
            )
            self._conn.execute(
                "DELETE FROM index_versions WHERE index_version=?", (index_version,)
            )

    @staticmethod
    def _row_to_version(row: sqlite3.Row) -> IndexVersion:
        return IndexVersion(
            index_version=row["index_version"],
            tenant_id=row["tenant_id"],
            status=IndexVersionStatus(row["status"]),
            doc_count=row["doc_count"],
            chunk_count=row["chunk_count"],
            checksum=row["checksum"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def build_metadata_store(settings):
    backend = settings.storage.metadata_backend
    if backend == "sqlite":
        return MetadataStore(settings.storage.metadata_db)
    if backend == "postgres":
        from rag.storage.postgres_store import PostgresMetadataStore

        return PostgresMetadataStore(
            settings.storage.postgres_dsn.get_secret_value(),
            settings.storage.postgres_pool_min_size,
            settings.storage.postgres_pool_max_size,
        )
    raise ValueError(f"未知 metadata_backend: {backend}")
