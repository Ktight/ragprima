from __future__ import annotations

import os
import uuid

import pytest
from pydantic import ValidationError

from rag.cluster.redis_state import (
    RedisAnswerCache,
    RedisCoordinator,
    RedisShortTermMemory,
)
from rag.config import Settings
from rag.models import Answer


def test_cluster_profile_rejects_node_local_state():
    with pytest.raises(ValidationError, match="metadata_backend=postgres"):
        Settings(cluster={"mode": "cluster"})


def test_cluster_profile_rejects_disabled_shared_cache():
    with pytest.raises(ValidationError, match="cache.enabled"):
        Settings(
            cluster={"mode": "cluster"},
            storage={
                "metadata_backend": "postgres",
                "vector_backend": "postgres",
                "sparse_backend": "postgres",
                "postgres_dsn": "postgresql://rag:test@127.0.0.1/rag",
            },
            cache={
                "enabled": False,
                "backend": "redis",
                "redis_url": "redis://127.0.0.1:6379/0",
            },
            agent={"memory_backend": "redis"},
        )


def test_cluster_profile_accepts_shared_backends():
    settings = Settings(
        cluster={"mode": "cluster", "instance_id": "rag-a"},
        storage={
            "metadata_backend": "postgres",
            "vector_backend": "postgres",
            "sparse_backend": "postgres",
            "postgres_dsn": "postgresql://rag:test@127.0.0.1/rag",
        },
        cache={"backend": "redis", "redis_url": "redis://127.0.0.1:6379/0"},
        agent={"memory_backend": "redis"},
    )
    assert settings.cluster.mode == "cluster"


def test_cluster_profile_rejects_invalid_pool_and_lock_values():
    with pytest.raises(ValidationError, match="postgres_pool_max_size"):
        Settings(
            storage={
                "postgres_pool_min_size": 5,
                "postgres_pool_max_size": 2,
            }
        )
    with pytest.raises(ValidationError, match="greater than or equal to 3"):
        Settings(cluster={"ingest_lock_ttl_seconds": 1})


@pytest.mark.skipif(
    not os.environ.get("RAG_TEST_REDIS_URL"),
    reason="RAG_TEST_REDIS_URL is required for the live Redis gate",
)
def test_two_instances_share_cache_memory_and_lock():
    url = os.environ["RAG_TEST_REDIS_URL"]
    prefix = f"rag-test:{uuid.uuid4().hex}"
    cache_a = RedisAnswerCache(url, ttl_seconds=30, key_prefix=prefix)
    cache_b = RedisAnswerCache(url, ttl_seconds=30, key_prefix=prefix)
    memory_a = RedisShortTermMemory(url, window=4, ttl_seconds=30, key_prefix=prefix)
    memory_b = RedisShortTermMemory(url, window=4, ttl_seconds=30, key_prefix=prefix)
    coordinator_a = RedisCoordinator(url, ttl_seconds=3, key_prefix=prefix)
    coordinator_b = RedisCoordinator(url, ttl_seconds=3, key_prefix=prefix)
    try:
        answer = Answer(text="shared", confidence=0.9, sources=[])
        cache_a.put("q", answer, "tenant-a", "v1")
        cached = cache_b.get("q", "tenant-a", "v1")
        assert cached is not None
        assert cached.text == "shared"
        assert cached.cached is True
        assert cache_b.get("q", "tenant-b", "v1") is None

        memory_a.append("tenant-a:s1", "user", "hello")
        assert memory_b.recent("tenant-a:s1")[0]["content"] == "hello"

        with coordinator_a.ingest_lock("tenant-a"):
            with pytest.raises(RuntimeError, match="already has an indexing operation"):
                with coordinator_b.ingest_lock("tenant-a"):
                    pass
    finally:
        cache_a.clear()
        cache_a.close()
        cache_b.close()
        memory_a.close()
        memory_b.close()
        coordinator_a.close()
        coordinator_b.close()


@pytest.mark.skipif(
    not os.environ.get("RAG_TEST_POSTGRES_DSN"),
    reason="RAG_TEST_POSTGRES_DSN is required for the live PostgreSQL gate",
)
def test_two_instances_share_postgres_metadata_dense_and_sparse_indexes():
    from rag.models import Chunk, Document, IndexVersion
    from rag.storage.postgres_store import (
        PostgresMetadataStore,
        PostgresSparseIndex,
        PostgresVectorStore,
    )

    dsn = os.environ["RAG_TEST_POSTGRES_DSN"]
    suffix = uuid.uuid4().hex
    version_id = f"v-{suffix}"
    tenant_id = f"tenant-{suffix}"
    document = Document(
        doc_id=f"doc-{suffix}",
        source_path="live-gate.md",
        format="md",
        title="live gate",
        tenant_id=tenant_id,
        index_version=version_id,
    )
    chunk = Chunk(
        chunk_id=f"chunk-{suffix}",
        node_id=f"node-{suffix}",
        doc_id=document.doc_id,
        text="shared postgres retrieval gate",
        tenant_id=tenant_id,
        index_version=version_id,
    )
    version = IndexVersion(
        index_version=version_id,
        tenant_id=tenant_id,
        doc_count=1,
        chunk_count=1,
        checksum=suffix,
    )
    metadata_a = PostgresMetadataStore(dsn)
    vector_a = PostgresVectorStore(dsn, dimension=16)
    sparse_a = PostgresSparseIndex(dsn)
    metadata_b = PostgresMetadataStore(dsn)
    vector_b = PostgresVectorStore(dsn, dimension=16)
    sparse_b = PostgresSparseIndex(dsn)
    try:
        metadata_a.save_index(version, [document], [])
        vector_a.upsert([chunk], [[1.0] + [0.0] * 15])
        sparse_a.add([chunk])
        metadata_a.activate_version(version_id, tenant_id)

        assert metadata_b.get_active_version(tenant_id).index_version == version_id
        dense = vector_b.query(
            [1.0] + [0.0] * 15,
            top_n=2,
            tenant_id=tenant_id,
            index_version=version_id,
        )
        sparse = sparse_b.query(
            "postgres retrieval",
            top_n=2,
            tenant_id=tenant_id,
            index_version=version_id,
        )
        assert dense[0].chunk.chunk_id == chunk.chunk_id
        assert sparse[0].chunk.chunk_id == chunk.chunk_id
        assert not vector_b.query(
            [1.0] + [0.0] * 15,
            top_n=2,
            tenant_id="other",
            index_version=version_id,
        )
    finally:
        vector_a.delete_version(version_id)
        sparse_a.delete_version(version_id)
        for store in (
            metadata_a,
            vector_a,
            sparse_a,
            metadata_b,
            vector_b,
            sparse_b,
        ):
            store.close()
