"""PostgreSQL-backed shared stores for multi-node deployments."""

from __future__ import annotations

from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from rag.models import Chunk, Document, IndexVersion, IndexVersionStatus, Node, ScoredChunk
from rag.text_utils import tokenize


class _PostgresPool:
    def __init__(self, dsn: str, min_size: int = 1, max_size: int = 10):
        self._pool = ConnectionPool(
            conninfo=dsn,
            min_size=min_size,
            max_size=max_size,
            kwargs={"row_factory": dict_row},
            open=True,
        )

    def close(self) -> None:
        self._pool.close()

    def ping(self) -> bool:
        with self._pool.connection() as conn, conn.cursor() as cur:
            return cur.execute("SELECT 1").fetchone() is not None


class PostgresMetadataStore(_PostgresPool):
    """Shared metadata with transaction-scoped tenant activation locks."""

    def __init__(self, dsn: str, min_size: int = 1, max_size: int = 10):
        super().__init__(dsn, min_size, max_size)
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS rag_index_versions (
                    index_version TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    doc_count INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    checksum TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_active_tenant
                ON rag_index_versions(tenant_id) WHERE status = 'active';
                CREATE INDEX IF NOT EXISTS idx_rag_versions_tenant_created
                ON rag_index_versions(tenant_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS rag_documents (
                    doc_id TEXT PRIMARY KEY,
                    source_path TEXT NOT NULL,
                    format TEXT NOT NULL,
                    title TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    index_version TEXT NOT NULL REFERENCES rag_index_versions(index_version)
                        ON DELETE CASCADE,
                    created_at TIMESTAMPTZ NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rag_nodes (
                    node_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    parent_id TEXT,
                    level TEXT NOT NULL,
                    title TEXT NOT NULL,
                    index_version TEXT NOT NULL REFERENCES rag_index_versions(index_version)
                        ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_rag_nodes_version
                ON rag_nodes(index_version);
                """
            )

    @staticmethod
    def _version_values(version: IndexVersion) -> tuple:
        return (
            version.index_version,
            version.tenant_id,
            version.status.value,
            version.doc_count,
            version.chunk_count,
            version.checksum,
            version.created_at,
        )

    @staticmethod
    def _row_to_version(row: dict) -> IndexVersion:
        return IndexVersion(
            index_version=row["index_version"],
            tenant_id=row["tenant_id"],
            status=IndexVersionStatus(row["status"]),
            doc_count=row["doc_count"],
            chunk_count=row["chunk_count"],
            checksum=row["checksum"],
            created_at=row["created_at"],
        )

    def save_version(self, version: IndexVersion) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO rag_index_versions VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (index_version) DO UPDATE SET
                    tenant_id=EXCLUDED.tenant_id, status=EXCLUDED.status,
                    doc_count=EXCLUDED.doc_count, chunk_count=EXCLUDED.chunk_count,
                    checksum=EXCLUDED.checksum, created_at=EXCLUDED.created_at
                """,
                self._version_values(version),
            )

    def add_document(self, doc: Document) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO rag_documents VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (doc_id) DO UPDATE SET
                    source_path=EXCLUDED.source_path, format=EXCLUDED.format,
                    title=EXCLUDED.title, tenant_id=EXCLUDED.tenant_id,
                    index_version=EXCLUDED.index_version, created_at=EXCLUDED.created_at
                """,
                (
                    doc.doc_id,
                    doc.source_path,
                    doc.format,
                    doc.title,
                    doc.tenant_id,
                    doc.index_version,
                    doc.created_at,
                ),
            )

    def add_nodes(self, nodes: list[Node], index_version: str) -> None:
        if not nodes:
            return
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO rag_nodes VALUES (%s,%s,%s,%s,%s,%s)
                ON CONFLICT (node_id) DO UPDATE SET
                    doc_id=EXCLUDED.doc_id, parent_id=EXCLUDED.parent_id,
                    level=EXCLUDED.level, title=EXCLUDED.title,
                    index_version=EXCLUDED.index_version
                """,
                [
                    (
                        node.node_id,
                        node.doc_id,
                        node.parent_id,
                        node.level.value,
                        node.title,
                        index_version,
                    )
                    for node in nodes
                ],
            )

    def save_index(
        self,
        version: IndexVersion,
        documents: list[Document],
        nodes: list[Node],
    ) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO rag_index_versions VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (index_version) DO UPDATE SET
                    tenant_id=EXCLUDED.tenant_id, status=EXCLUDED.status,
                    doc_count=EXCLUDED.doc_count, chunk_count=EXCLUDED.chunk_count,
                    checksum=EXCLUDED.checksum, created_at=EXCLUDED.created_at
                """,
                self._version_values(version),
            )
            cur.executemany(
                """
                INSERT INTO rag_documents VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (doc_id) DO UPDATE SET
                    source_path=EXCLUDED.source_path, format=EXCLUDED.format,
                    title=EXCLUDED.title, tenant_id=EXCLUDED.tenant_id,
                    index_version=EXCLUDED.index_version, created_at=EXCLUDED.created_at
                """,
                [
                    (
                        doc.doc_id,
                        doc.source_path,
                        doc.format,
                        doc.title,
                        doc.tenant_id,
                        doc.index_version,
                        doc.created_at,
                    )
                    for doc in documents
                ],
            )
            cur.executemany(
                """
                INSERT INTO rag_nodes VALUES (%s,%s,%s,%s,%s,%s)
                ON CONFLICT (node_id) DO UPDATE SET
                    doc_id=EXCLUDED.doc_id, parent_id=EXCLUDED.parent_id,
                    level=EXCLUDED.level, title=EXCLUDED.title,
                    index_version=EXCLUDED.index_version
                """,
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

    def node_index(self, index_version: str) -> dict[str, tuple[str, str | None]]:
        with self._pool.connection() as conn, conn.cursor() as cur:
            rows = cur.execute(
                "SELECT node_id,title,parent_id FROM rag_nodes WHERE index_version=%s",
                (index_version,),
            ).fetchall()
        return {row["node_id"]: (row["title"], row["parent_id"]) for row in rows}

    def get_version(self, index_version: str) -> IndexVersion | None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            row = cur.execute(
                "SELECT * FROM rag_index_versions WHERE index_version=%s",
                (index_version,),
            ).fetchone()
        return self._row_to_version(row) if row else None

    def list_versions(self, tenant_id: str | None = None) -> list[IndexVersion]:
        with self._pool.connection() as conn, conn.cursor() as cur:
            if tenant_id is None:
                rows = cur.execute(
                    "SELECT * FROM rag_index_versions ORDER BY created_at DESC"
                ).fetchall()
            else:
                rows = cur.execute(
                    """
                    SELECT * FROM rag_index_versions
                    WHERE tenant_id=%s ORDER BY created_at DESC
                    """,
                    (tenant_id,),
                ).fetchall()
        return [self._row_to_version(row) for row in rows]

    def get_active_version(self, tenant_id: str = "default") -> IndexVersion | None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            row = cur.execute(
                """
                SELECT * FROM rag_index_versions
                WHERE tenant_id=%s AND status='active'
                ORDER BY created_at DESC LIMIT 1
                """,
                (tenant_id,),
            ).fetchone()
        return self._row_to_version(row) if row else None

    def activate_version(self, index_version: str, tenant_id: str | None = None) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            row = cur.execute(
                """
                SELECT index_version,tenant_id FROM rag_index_versions
                WHERE index_version=%s
                """,
                (index_version,),
            ).fetchone()
            if not row:
                raise ValueError(f"版本不存在: {index_version}")
            version_tenant = row["tenant_id"]
            if tenant_id is not None and tenant_id != version_tenant:
                raise ValueError("版本不属于指定租户")
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"rag-activate:{version_tenant}",),
            )
            cur.execute(
                """
                UPDATE rag_index_versions SET status='rollback'
                WHERE tenant_id=%s AND status='active'
                """,
                (version_tenant,),
            )
            cur.execute(
                "UPDATE rag_index_versions SET status='active' WHERE index_version=%s",
                (index_version,),
            )

    def rollback_to(self, index_version: str, tenant_id: str | None = None) -> None:
        self.activate_version(index_version, tenant_id)

    def delete_version(self, index_version: str, tenant_id: str | None = None) -> None:
        version = self.get_version(index_version)
        if version is None:
            return
        if tenant_id is not None and version.tenant_id != tenant_id:
            raise ValueError("版本不属于指定租户")
        if version.status == IndexVersionStatus.ACTIVE:
            raise ValueError("不能删除 active 版本，请先激活或回滚到其它版本")
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM rag_index_versions WHERE index_version=%s",
                (index_version,),
            )


class PostgresVectorStore(_PostgresPool):
    """pgvector cosine retrieval shared by every RAG replica."""

    def __init__(self, dsn: str, dimension: int, min_size: int = 1, max_size: int = 10):
        super().__init__(dsn, min_size, max_size)
        self._dimension = dimension
        with self._pool.connection() as conn:
            register_vector(conn)
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS rag_vectors (
                        chunk_id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        index_version TEXT NOT NULL,
                        embedding vector({dimension}) NOT NULL,
                        chunk_json JSONB NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_rag_vectors_scope
                    ON rag_vectors(tenant_id, index_version);
                    CREATE INDEX IF NOT EXISTS idx_rag_vectors_hnsw
                    ON rag_vectors USING hnsw (embedding vector_cosine_ops);
                    """
                )

    def _connection(self):
        return self._pool.connection()

    def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        if any(len(vector) != self._dimension for vector in vectors):
            raise ValueError(f"embedding dimension must be {self._dimension}")
        with self._connection() as conn:
            register_vector(conn)
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO rag_vectors VALUES (%s,%s,%s,%s,%s::jsonb)
                    ON CONFLICT (chunk_id) DO UPDATE SET
                        tenant_id=EXCLUDED.tenant_id,
                        index_version=EXCLUDED.index_version,
                        embedding=EXCLUDED.embedding,
                        chunk_json=EXCLUDED.chunk_json
                    """,
                    [
                        (
                            chunk.chunk_id,
                            chunk.tenant_id,
                            chunk.index_version,
                            vector,
                            chunk.model_dump_json(),
                        )
                        for chunk, vector in zip(chunks, vectors)
                    ],
                )

    def query(
        self,
        vector: list[float],
        top_n: int,
        tenant_id: str = "default",
        index_version: str | None = None,
        filters: dict | None = None,
    ) -> list[ScoredChunk]:
        clauses = ["tenant_id=%s"]
        where_params: list[object] = [tenant_id]
        if index_version is not None:
            clauses.append("index_version=%s")
            where_params.append(index_version)
        params: list[object] = [
            vector,
            *where_params,
            vector,
            max(top_n * 4, top_n),
        ]
        with self._connection() as conn:
            register_vector(conn)
            with conn.cursor() as cur:
                rows = cur.execute(
                    f"""
                    SELECT chunk_json, 1 - (embedding <=> %s) AS score
                    FROM rag_vectors WHERE {' AND '.join(clauses)}
                    ORDER BY embedding <=> %s LIMIT %s
                    """,
                    params,
                ).fetchall()
        results: list[ScoredChunk] = []
        for row in rows:
            chunk = Chunk.model_validate(row["chunk_json"])
            if filters and any(chunk.metadata.get(k) != v for k, v in filters.items()):
                continue
            results.append(ScoredChunk(chunk=chunk, score=float(row["score"]), source="dense"))
            if len(results) >= top_n:
                break
        return results

    def get_chunk(self, chunk_id: str) -> Chunk | None:
        with self._connection() as conn, conn.cursor() as cur:
            row = cur.execute(
                "SELECT chunk_json FROM rag_vectors WHERE chunk_id=%s",
                (chunk_id,),
            ).fetchone()
        return Chunk.model_validate(row["chunk_json"]) if row else None

    def delete_version(self, index_version: str) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM rag_vectors WHERE index_version=%s", (index_version,))


class PostgresSparseIndex(_PostgresPool):
    """PostgreSQL GIN full-text sparse retrieval over deterministic tokenizer output."""

    def __init__(self, dsn: str, min_size: int = 1, max_size: int = 10):
        super().__init__(dsn, min_size, max_size)
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS rag_sparse_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    index_version TEXT NOT NULL,
                    search_text TEXT NOT NULL,
                    chunk_json JSONB NOT NULL,
                    search_vector TSVECTOR GENERATED ALWAYS AS
                        (to_tsvector('simple', search_text)) STORED
                );
                CREATE INDEX IF NOT EXISTS idx_rag_sparse_scope
                ON rag_sparse_chunks(tenant_id, index_version);
                CREATE INDEX IF NOT EXISTS idx_rag_sparse_search
                ON rag_sparse_chunks USING GIN(search_vector);
                """
            )

    def add(self, chunks: list[Chunk]) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO rag_sparse_chunks
                    (chunk_id,tenant_id,index_version,search_text,chunk_json)
                VALUES (%s,%s,%s,%s,%s::jsonb)
                ON CONFLICT (chunk_id) DO UPDATE SET
                    tenant_id=EXCLUDED.tenant_id,
                    index_version=EXCLUDED.index_version,
                    search_text=EXCLUDED.search_text,
                    chunk_json=EXCLUDED.chunk_json
                """,
                [
                    (
                        chunk.chunk_id,
                        chunk.tenant_id,
                        chunk.index_version,
                        " ".join(tokenize(chunk.text)),
                        chunk.model_dump_json(),
                    )
                    for chunk in chunks
                ],
            )

    def query(
        self,
        query: str,
        top_n: int,
        tenant_id: str = "default",
        index_version: str | None = None,
    ) -> list[ScoredChunk]:
        terms = [term.replace("'", "") for term in tokenize(query) if term.strip()]
        if not terms:
            return []
        tsquery = " | ".join(terms)
        clauses = ["tenant_id=%s", "search_vector @@ to_tsquery('simple', %s)"]
        where_params: list[object] = [tenant_id, tsquery]
        if index_version is not None:
            clauses.append("index_version=%s")
            where_params.append(index_version)
        params: list[object] = [tsquery, *where_params, top_n]
        with self._pool.connection() as conn, conn.cursor() as cur:
            rows = cur.execute(
                f"""
                SELECT chunk_json,
                       ts_rank_cd(search_vector, to_tsquery('simple', %s)) AS score
                FROM rag_sparse_chunks WHERE {' AND '.join(clauses)}
                ORDER BY score DESC LIMIT %s
                """,
                params,
            ).fetchall()
        return [
            ScoredChunk(
                chunk=Chunk.model_validate(row["chunk_json"]),
                score=float(row["score"]),
                source="sparse",
            )
            for row in rows
        ]

    def delete_version(self, index_version: str) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM rag_sparse_chunks WHERE index_version=%s",
                (index_version,),
            )
