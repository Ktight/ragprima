"""依赖组装 (轻量 DI 容器)。

集中构建各组件并注入, 单例复用存储/模型, 供 CLI 与服务层使用。
阶段二/三可在此替换为 Agent / gRPC 客户端而不动核心链路。
"""

from __future__ import annotations

from rag.agent.arbiter import Arbiter
from rag.agent.evaluator import Evaluator
from rag.agent.loop import AgentLoop
from rag.agent.memory import InMemoryShortTerm, LongTermMemory
from rag.agent.pipeline import AgentPipeline
from rag.agent.router import Router
from rag.agent.tools import ToolRegistry
from rag.cache.semantic_cache import SemanticCache
from rag.config import Settings, get_settings
from rag.generation.generator import Generator
from rag.generation.models import build_embedder, build_llm, build_reranker
from rag.indexing.pipeline import IndexingPipeline
from rag.interfaces.base import Embedder, LLMClient, Reranker, SparseIndex, VectorStore
from rag.retrieval.retriever import Retriever
from rag.service.pipeline import QueryPipeline
from rag.storage.metadata_store import MetadataStore
from rag.storage.sparse_index import build_sparse_index
from rag.storage.vector_store import build_vector_store


class Container:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.embedder: Embedder = build_embedder(self.settings)
        self.reranker: Reranker = build_reranker(self.settings)
        self.llm: LLMClient = build_llm(self.settings)
        self.vector_store: VectorStore = build_vector_store(self.settings)
        self.sparse_index: SparseIndex = build_sparse_index(self.settings)
        self.metadata_store = MetadataStore(self.settings.storage.metadata_db)
        self.cache = (
            SemanticCache(self.embedder, self.settings.cache.similarity_threshold)
            if self.settings.cache.enabled
            else None
        )
        # Agent 层单例 (阶段二)
        self._short_term: InMemoryShortTerm | None = None
        self._long_term: LongTermMemory | None = None

    def indexing_pipeline(self) -> IndexingPipeline:
        return IndexingPipeline(
            settings=self.settings,
            embedder=self.embedder,
            vector_store=self.vector_store,
            sparse_index=self.sparse_index,
            metadata_store=self.metadata_store,
        )

    def retriever(self, index_version: str | None = None) -> Retriever:
        node_index = self.metadata_store.node_index(index_version) if index_version else {}
        return Retriever(
            settings=self.settings,
            embedder=self.embedder,
            reranker=self.reranker,
            vector_store=self.vector_store,
            sparse_index=self.sparse_index,
            node_index=node_index,
        )

    def generator(self) -> Generator:
        return Generator(settings=self.settings, llm=self.llm)

    def query_pipeline(self, index_version: str) -> QueryPipeline:
        return QueryPipeline(
            retriever=self.retriever(index_version),
            generator=self.generator(),
            index_version=index_version,
            cache=self.cache,
        )

    # ---- Agent 层 (阶段二)

    def short_term_memory(self) -> InMemoryShortTerm:
        if self._short_term is None:
            self._short_term = InMemoryShortTerm(self.settings.agent.short_term_window)
        return self._short_term

    def long_term_memory(self) -> LongTermMemory:
        if self._long_term is None:
            db = self.settings.storage.metadata_db.parent / "memory.db"
            self._long_term = LongTermMemory(db)
        return self._long_term

    def router(self) -> Router:
        return Router(self.settings, self.embedder, self.llm)

    def agent_loop(self, index_version: str) -> AgentLoop:
        return AgentLoop(
            settings=self.settings,
            retriever=self.retriever(index_version),
            evaluator=Evaluator(self.settings, self.llm),
            generator=self.generator(),
            index_version=index_version,
        )

    def agent_pipeline(self, index_version: str) -> AgentPipeline:
        return AgentPipeline(
            settings=self.settings,
            router=self.router(),
            loop=self.agent_loop(index_version),
            static_pipeline=self.query_pipeline(index_version),
            generator=self.generator(),
            arbiter=Arbiter(self.settings),
            tools=ToolRegistry(self.settings),
            short_term=self.short_term_memory(),
            long_term=self.long_term_memory(),
            index_version=index_version,
        )

    def close(self) -> None:
        """Release persistent store connections deterministically."""
        if self._long_term is not None:
            self._long_term.close()
            self._long_term = None
        for store in (self.vector_store, self.sparse_index):
            close = getattr(store, "close", None)
            if close is not None:
                close()
        self.metadata_store.close()
