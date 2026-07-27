"""核心抽象接口定义 (M0.5)。

采用 abc.ABC, 便于依赖注入与替换实现 (mock / bge / openai / chroma ...)。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from rag.models import Chunk, ScoredChunk


class Embedder(ABC):
    """密集向量嵌入器。"""

    @property
    @abstractmethod
    def dim(self) -> int:
        """向量维度。"""

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """批量编码文本为密集向量。"""

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]


class Reranker(ABC):
    """交叉编码器重排 (Cross-Encoder)。"""

    @abstractmethod
    def rerank(self, query: str, chunks: list[ScoredChunk], top_k: int) -> list[ScoredChunk]:
        """对候选精排, 返回 Top-K, source 标记为 'rerank'。"""


class LLMClient(ABC):
    """大模型客户端。"""

    @abstractmethod
    def generate(self, prompt: str, system: str | None = None) -> str:
        """同步生成。实现需自带超时/重试。"""


class VectorStore(ABC):
    """向量存储 (密集索引)。"""

    @abstractmethod
    def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        ...

    @abstractmethod
    def query(
        self,
        vector: list[float],
        top_n: int,
        tenant_id: str = "default",
        index_version: str | None = None,
        filters: dict | None = None,
    ) -> list[ScoredChunk]:
        ...

    @abstractmethod
    def get_chunk(self, chunk_id: str) -> Chunk | None:
        ...

    @abstractmethod
    def delete_version(self, index_version: str) -> None:
        ...


class SparseIndex(ABC):
    """稀疏索引 (BM25 关键词)。"""

    @abstractmethod
    def add(self, chunks: list[Chunk]) -> None:
        ...

    @abstractmethod
    def query(
        self,
        query: str,
        top_n: int,
        tenant_id: str = "default",
        index_version: str | None = None,
    ) -> list[ScoredChunk]:
        ...

    @abstractmethod
    def delete_version(self, index_version: str) -> None:
        ...
