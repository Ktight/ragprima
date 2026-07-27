"""M0 脚手架冒烟测试: 验证配置可加载、接口/模型可导入、TraceId 贯穿。"""

from __future__ import annotations

from rag.config import Settings, get_settings
from rag.interfaces import Embedder, LLMClient, Reranker, SparseIndex, VectorStore
from rag.models import Answer, Chunk, Document, IndexVersion, Node, ScoredChunk
from rag.observability import get_logger, new_trace_id, trace_context


def test_settings_load():
    s = get_settings()
    assert s.app_name == "domain-rag"
    assert s.chunking.chunk_size == 512
    assert 0 < s.retrieval.confidence_threshold < 1
    assert s.retrieval.rerank_top_k == 5


def test_settings_serialization_redacts_credentials():
    settings = Settings(
        models={"llm_api_key": "llm-secret-value"},
        security={
            "internal_token": "internal-secret-value",
            "admin_token": "admin-secret-value",
        },
    )
    serialized = settings.model_dump_json()
    assert "llm-secret-value" not in serialized
    assert "internal-secret-value" not in serialized
    assert "admin-secret-value" not in serialized
    assert "**********" in serialized


def test_interfaces_are_abstract():
    for cls in (Embedder, Reranker, LLMClient, VectorStore, SparseIndex):
        assert getattr(cls, "__abstractmethods__", None)


def test_models_construct():
    doc = Document(doc_id="d1", source_path="a.pdf", format="pdf")
    node = Node(node_id="n1", doc_id="d1")
    chunk = Chunk(chunk_id="c1", node_id="n1", doc_id="d1", text="hello")
    sc = ScoredChunk(chunk=chunk, score=0.9, source="dense")
    ans = Answer(text="ok", confidence=0.8)
    iv = IndexVersion(index_version="v1")
    assert doc.tenant_id == "default"
    assert node.level.value == "paragraph"
    assert sc.score == 0.9
    assert ans.fallback is False
    assert iv.status.value == "staged"


def test_trace_context():
    tid = new_trace_id()
    assert len(tid) == 16
    log = get_logger("test")
    with trace_context(tid) as active:
        assert active == tid
        log.info("inside trace")


def test_nested_trace_context_preserves_incoming_trace():
    with trace_context("gateway-trace") as outer:
        with trace_context() as inner:
            assert outer == inner == "gateway-trace"
