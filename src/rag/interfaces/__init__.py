"""抽象接口 (M0.5)。

核心链路只依赖这些接口, 便于阶段二接 LangGraph、阶段三接 Java 网关时替换实现。
"""

from rag.interfaces.base import (
    Embedder,
    LLMClient,
    Reranker,
    SparseIndex,
    VectorStore,
)

__all__ = ["Embedder", "Reranker", "LLMClient", "VectorStore", "SparseIndex"]
