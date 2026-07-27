"""离线索引编排 (M1.4-M1.7 / FR-1.4~FR-1.7)。

流程: 解析 -> 层次树 -> 分块 -> 预索引校验 -> 双向量化写入 -> 版本落库。
新版本先以 staged 落库, 校验通过后 activate; 支持一键回滚。
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from rag.config import Settings
from rag.indexing.chunker import chunk_document
from rag.indexing.hierarchy import build_hierarchy
from rag.indexing.parser import parse_document
from rag.interfaces.base import Embedder, SparseIndex, VectorStore
from rag.models import Chunk, Document, IndexVersion, IndexVersionStatus, Node
from rag.observability import get_logger
from rag.storage.metadata_store import MetadataStore

log = get_logger(__name__)

_SUPPORTED = {".md", ".markdown", ".txt", ".pdf", ".docx", ".doc", ".html", ".htm"}


@dataclass
class ValidationReport:
    """预索引校验报告 (FR-1.6)。"""

    duplicates: int = 0
    empty_chunks: int = 0
    oversized_chunks: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.empty_chunks == 0


class IndexingPipeline:
    def __init__(
        self,
        settings: Settings,
        embedder: Embedder,
        vector_store: VectorStore,
        sparse_index: SparseIndex,
        metadata_store: MetadataStore,
        coordinator=None,
    ):
        self.settings = settings
        self.embedder = embedder
        self.vector_store = vector_store
        self.sparse_index = sparse_index
        self.metadata_store = metadata_store
        self.coordinator = coordinator

    def _collect_files(self, path: Path) -> list[Path]:
        if path.is_file():
            return [path] if path.suffix.lower() in _SUPPORTED else []
        return sorted(p for p in path.rglob("*") if p.suffix.lower() in _SUPPORTED)

    def _validate(self, chunks: list[Chunk]) -> ValidationReport:
        report = ValidationReport()
        seen: set[str] = set()
        max_tokens = self.settings.chunking.chunk_size * 2
        for c in chunks:
            if not c.text.strip():
                report.empty_chunks += 1
                continue
            h = hashlib.md5(c.text.encode("utf-8")).hexdigest()
            c.metadata["hash"] = h
            if h in seen:
                report.duplicates += 1
            seen.add(h)
            if len(c.text) > max_tokens:
                report.oversized_chunks += 1
        if report.duplicates:
            report.warnings.append(f"重复块 {report.duplicates} 个")
        if report.oversized_chunks:
            report.warnings.append(f"超长块 {report.oversized_chunks} 个")
        return report

    def ingest(
        self,
        path: str | Path,
        tenant_id: str | None = None,
        activate: bool = True,
    ) -> IndexVersion:
        tenant_id = tenant_id or self.settings.storage.default_tenant
        if self.coordinator is None:
            return self._ingest(path, tenant_id, activate)
        with self.coordinator.ingest_lock(tenant_id):
            return self._ingest(path, tenant_id, activate)

    def _ingest(
        self,
        path: str | Path,
        tenant_id: str,
        activate: bool,
    ) -> IndexVersion:
        index_version = f"v-{uuid.uuid4().hex[:8]}"
        files = self._collect_files(Path(path))
        if not files:
            raise ValueError(f"未找到可解析文档: {path}")

        all_chunks: list[Chunk] = []
        documents: list[Document] = []
        all_nodes: list[Node] = []
        for fp in files:
            parsed = parse_document(fp)
            doc_id = f"d-{uuid.uuid4().hex[:8]}"
            nodes = build_hierarchy(doc_id, parsed)
            all_nodes.extend(hn.node for hn in nodes)
            chunks = chunk_document(
                doc_id=doc_id,
                nodes=nodes,
                chunk_size=self.settings.chunking.chunk_size,
                overlap_ratio=self.settings.chunking.overlap_ratio,
                tenant_id=tenant_id,
                index_version=index_version,
                source_path=parsed.source_path,
            )
            all_chunks.extend(chunks)
            documents.append(
                Document(
                    doc_id=doc_id, source_path=parsed.source_path, format=parsed.format,
                    title=parsed.title, tenant_id=tenant_id, index_version=index_version,
                )
            )
            log.info("解析 %s -> %d chunks", fp.name, len(chunks))

        report = self._validate(all_chunks)
        log.info("预索引校验: %s", report.warnings or "无告警")
        if not report.ok:
            raise ValueError(f"预索引校验失败: 空块 {report.empty_chunks} 个")

        valid_chunks = [c for c in all_chunks if c.text.strip()]
        vectors = self.embedder.embed([c.text for c in valid_chunks])
        checksum = hashlib.md5(
            "".join(c.metadata.get("hash", "") for c in valid_chunks).encode()
        ).hexdigest()
        version = IndexVersion(
            index_version=index_version,
            tenant_id=tenant_id,
            status=IndexVersionStatus.STAGED,
            doc_count=len(documents),
            chunk_count=len(valid_chunks),
            checksum=checksum,
        )
        try:
            self.vector_store.upsert(valid_chunks, vectors)
            self.sparse_index.add(valid_chunks)
            self.metadata_store.save_index(version, documents, all_nodes)
            if activate:
                self.metadata_store.activate_version(index_version, tenant_id)
                version.status = IndexVersionStatus.ACTIVE
        except Exception:
            self.vector_store.delete_version(index_version)
            self.sparse_index.delete_version(index_version)
            self.metadata_store.delete_version(index_version, tenant_id)
            raise
        log.info("索引 %s 完成 (%d docs, %d chunks)", index_version, len(documents), len(valid_chunks))
        return version

    def rollback(self, index_version: str, tenant_id: str | None = None) -> None:
        """一键回滚到指定历史版本 (FR-1.7 / 需求 3.4)。"""
        version = self.metadata_store.get_version(index_version)
        lock_tenant = tenant_id or (version.tenant_id if version else "")
        if self.coordinator is None:
            self.metadata_store.rollback_to(index_version, tenant_id)
        else:
            with self.coordinator.ingest_lock(lock_tenant):
                self.metadata_store.rollback_to(index_version, tenant_id)
        log.info("已回滚 active 版本 -> %s", index_version)

    def delete_version(self, index_version: str, tenant_id: str | None = None) -> None:
        """Delete a non-active version from every persistent store."""
        version = self.metadata_store.get_version(index_version)
        if version is None:
            return
        if tenant_id is not None and version.tenant_id != tenant_id:
            raise ValueError("版本不属于指定租户")
        if version.status == IndexVersionStatus.ACTIVE:
            raise ValueError("不能删除 active 版本，请先激活或回滚到其它版本")
        if self.coordinator is None:
            self._delete_version(index_version, version.tenant_id)
        else:
            with self.coordinator.ingest_lock(version.tenant_id):
                self._delete_version(index_version, version.tenant_id)
        log.info("已删除租户 %s 的索引版本 %s", version.tenant_id, index_version)

    def _delete_version(self, index_version: str, tenant_id: str) -> None:
        self.vector_store.delete_version(index_version)
        self.sparse_index.delete_version(index_version)
        self.metadata_store.delete_version(index_version, tenant_id)
