CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS rag_index_versions (
    index_version TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'staged', 'rollback')),
    doc_count INTEGER NOT NULL CHECK (doc_count >= 0),
    chunk_count INTEGER NOT NULL CHECK (chunk_count >= 0),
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
CREATE INDEX IF NOT EXISTS idx_rag_nodes_version ON rag_nodes(index_version);

CREATE TABLE IF NOT EXISTS rag_sparse_chunks (
    chunk_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    index_version TEXT NOT NULL,
    chunk_json JSONB NOT NULL,
    search_text TEXT NOT NULL,
    search_vector TSVECTOR GENERATED ALWAYS AS
        (to_tsvector('simple', search_text)) STORED
);
CREATE INDEX IF NOT EXISTS idx_rag_sparse_scope
    ON rag_sparse_chunks(tenant_id, index_version);
CREATE INDEX IF NOT EXISTS idx_rag_sparse_search
    ON rag_sparse_chunks USING GIN(search_vector);
