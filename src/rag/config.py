"""集中配置。

所有阈值/模型地址集中于此，支持 .env 与环境变量覆盖 (前缀 RAG_)。
对应需求 NFR-5: 可配置。
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ChunkingSettings(BaseSettings):
    """分块策略配置 (M1.3)。"""

    chunk_size: int = 512
    overlap_ratio: float = 0.15
    sentence_window: int = 2  # 句子窗口召回时前后扩展句数


class RetrievalSettings(BaseSettings):
    """检索链路配置 (M3)。"""

    recall_top_n: int = 50  # 每路召回数
    rrf_top_k: int = 100  # RRF 融合后候选数
    rrf_k: int = 60  # RRF 常数
    rerank_top_k: int = 5  # 重排后送入 LLM 的片段数
    confidence_threshold: float = 0.5  # 低于则走安全通道 (医疗级可调至 0.95)
    recursive_max_depth: int = 1  # 递归补父级层数
    recursive_decay: float = 0.5  # 递归权重衰减系数
    max_context_tokens: int = 10000  # 超过触发上下文压缩


class CacheSettings(BaseSettings):
    """语义缓存配置 (M5)。"""

    enabled: bool = True
    backend: Literal["memory", "redis"] = "memory"
    similarity_threshold: float = 0.95  # 仅命中高度相似问题
    redis_url: SecretStr = SecretStr("")
    ttl_seconds: int = Field(default=3600, gt=0)
    key_prefix: str = "rag"


class ModelSettings(BaseSettings):
    """模型配置 (抽象实现的连接参数)。"""

    embedder: Literal["mock", "bge"] = "mock"
    embedder_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_dimension: int = Field(default=256, gt=0)
    reranker: Literal["mock", "bge"] = "mock"
    reranker_model: str = "BAAI/bge-reranker-base"
    llm: Literal["mock", "openai"] = "mock"
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = "http://localhost:11434/v1"
    model_config = SettingsConfigDict(validate_assignment=True)

    llm_api_key: SecretStr = SecretStr("not-set")
    request_timeout: float = 60.0
    max_retries: int = 2


class AgentSettings(BaseSettings):
    """Agentic 层配置 (阶段二)。"""

    enabled: bool = False  # /query 是否走 Agent 编排
    max_turns: int = 3  # 环形最大迭代次数 (铁律 <=3)
    recursion_limit: int = 8  # 状态机总步数上限
    l2_intent_threshold: float = 0.75  # L2 语义路由命中阈值
    l3_timeout: float = 3.0  # L3 LLM 路由独立短超时
    tool_timeout: float = 5.0  # 工具调用超时
    tool_retries: int = 1  # 工具重试次数
    stall_similarity: float = 0.95  # 原地踏步熔断阈值
    short_term_window: int = 6  # 短期记忆保留最近 N 条
    llm_confidence_default: float = 0.6  # mock 下 LLM 自信度默认值
    memory_backend: Literal["memory", "redis"] = "memory"
    memory_ttl_seconds: int = Field(default=86400, gt=0)


class StorageSettings(BaseSettings):
    """存储配置 (M2)。"""

    index_dir: Path = PROJECT_ROOT / "data" / "index"
    raw_dir: Path = PROJECT_ROOT / "data" / "raw"
    metadata_db: Path = PROJECT_ROOT / "data" / "index" / "metadata.db"
    metadata_backend: Literal["sqlite", "postgres"] = "sqlite"
    vector_backend: Literal["sqlite", "memory", "chroma", "postgres"] = "sqlite"
    sparse_backend: Literal["sqlite", "memory", "postgres"] = "sqlite"
    vector_db: Path | None = None
    sparse_db: Path | None = None
    postgres_dsn: SecretStr = SecretStr("")
    postgres_pool_min_size: int = Field(default=1, ge=1)
    postgres_pool_max_size: int = Field(default=10, ge=1)
    default_tenant: str = "default"


class ClusterSettings(BaseSettings):
    """Multi-node coordination and startup safety."""

    mode: Literal["single", "cluster"] = "single"
    instance_id: str = ""
    ingest_lock_ttl_seconds: int = Field(default=900, ge=3)
    shutdown_grace_seconds: int = Field(default=30, ge=1)


class SecuritySettings(BaseSettings):
    """Service-to-service and administrative API authentication."""

    model_config = SettingsConfigDict(validate_assignment=True)

    internal_token: SecretStr = SecretStr("")
    admin_token: SecretStr = SecretStr("")
    max_request_bytes: int = 1_048_576


class EvaluationSettings(BaseSettings):
    """Release-gate thresholds for deterministic offline evaluation."""

    rag_recall_min: float = 0.80
    rag_accuracy_min: float = 0.80
    rag_source_recall_min: float = 1.0
    rag_citation_accuracy_min: float = 1.0
    rag_no_answer_accuracy_min: float = 1.0
    agent_route_accuracy_min: float = 0.80
    agent_guard_compliance_min: float = 1.0
    agent_assertion_pass_min: float = 1.0


class Settings(BaseSettings):
    """全局配置根。环境变量前缀 RAG_，嵌套用 __ 分隔 (如 RAG_RETRIEVAL__RERANK_TOP_K)。"""

    model_config = SettingsConfigDict(
        env_prefix="RAG_",
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "domain-rag"
    log_level: str = "INFO"

    chunking: ChunkingSettings = Field(default_factory=ChunkingSettings)
    retrieval: RetrievalSettings = Field(default_factory=RetrievalSettings)
    cache: CacheSettings = Field(default_factory=CacheSettings)
    models: ModelSettings = Field(default_factory=ModelSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    agent: AgentSettings = Field(default_factory=AgentSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    evaluation: EvaluationSettings = Field(default_factory=EvaluationSettings)
    cluster: ClusterSettings = Field(default_factory=ClusterSettings)

    @model_validator(mode="after")
    def validate_cluster_profile(self) -> "Settings":
        if self.storage.postgres_pool_max_size < self.storage.postgres_pool_min_size:
            raise ValueError("postgres_pool_max_size must be >= postgres_pool_min_size")
        if self.cluster.mode == "cluster":
            if self.storage.metadata_backend != "postgres":
                raise ValueError("cluster mode requires storage.metadata_backend=postgres")
            if self.storage.vector_backend != "postgres":
                raise ValueError("cluster mode requires storage.vector_backend=postgres")
            if self.storage.sparse_backend != "postgres":
                raise ValueError("cluster mode requires storage.sparse_backend=postgres")
            if not self.storage.postgres_dsn.get_secret_value():
                raise ValueError("cluster mode requires storage.postgres_dsn")
            if (
                not self.cache.enabled
                or self.cache.backend != "redis"
                or not self.cache.redis_url.get_secret_value()
            ):
                raise ValueError(
                    "cluster mode requires cache.enabled, cache.backend=redis "
                    "and cache.redis_url"
                )
            if self.agent.memory_backend != "redis":
                raise ValueError("cluster mode requires agent.memory_backend=redis")
        return self


_settings: Settings | None = None


def get_settings() -> Settings:
    """获取全局单例配置。"""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
