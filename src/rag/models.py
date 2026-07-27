"""核心数据模型 (M2.1)。

对应需求文档第八节: 溯源绑定数据模型。
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field, field_validator


def _now() -> datetime:
    return datetime.now(timezone.utc)


class NodeLevel(str, Enum):
    """层次索引层级 (篇/章/节/段)。"""

    BOOK = "book"
    CHAPTER = "chapter"
    SECTION = "section"
    PARAGRAPH = "paragraph"


class Document(BaseModel):
    doc_id: str
    source_path: str
    format: str
    title: str = ""
    tenant_id: str = "default"
    index_version: str = ""
    created_at: datetime = Field(default_factory=_now)


class Node(BaseModel):
    """层次树节点。"""

    node_id: str
    doc_id: str
    parent_id: str | None = None
    level: NodeLevel = NodeLevel.PARAGRAPH
    title: str = ""
    order: int = 0


class Chunk(BaseModel):
    """物理切块, 检索与溯源的最小单元。"""

    chunk_id: str
    node_id: str
    doc_id: str
    text: str
    start: int = 0
    end: int = 0
    tenant_id: str = "default"
    index_version: str = ""
    metadata: dict = Field(default_factory=dict)  # page, section_path, hash 等


class ScoredChunk(BaseModel):
    """带分数的检索结果。"""

    chunk: Chunk
    score: float
    source: str = ""  # dense | sparse | rrf | rerank


class Provenance(BaseModel):
    """溯源: 答案句 -> 来源片段的 1:N 绑定 (FR-3.2)。"""

    sentence_idx: int
    chunk_id: str
    doc_id: str
    score: float
    location: dict = Field(default_factory=dict)  # source_path, page, section_path


class Answer(BaseModel):
    text: str
    confidence: float
    sources: list[Provenance] = Field(default_factory=list)
    trace_id: str = "-"
    cached: bool = False
    fallback: bool = False  # 是否走了安全通道 (无法回答)


class IndexVersionStatus(str, Enum):
    ACTIVE = "active"
    STAGED = "staged"
    ROLLBACK = "rollback"


class IndexVersion(BaseModel):
    index_version: str
    tenant_id: str = "default"
    status: IndexVersionStatus = IndexVersionStatus.STAGED
    doc_count: int = 0
    chunk_count: int = 0
    checksum: str = ""
    created_at: datetime = Field(default_factory=_now)


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4096)
    session_id: str | None = Field(default=None, max_length=128)
    tenant_id: str = Field(
        default="default",
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    )
    filters: dict = Field(default_factory=dict)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be blank")
        return value

    @field_validator("filters")
    @classmethod
    def filters_must_be_bounded(cls, value: dict) -> dict:
        if len(value) > 20:
            raise ValueError("filters may contain at most 20 entries")
        return value
