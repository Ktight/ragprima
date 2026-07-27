"""生成与强制溯源 (M4 / FR-3, ragmerge §3.5)。

- 置信度过低/无上下文 -> 强制安全通道 (FR-3.3), 禁裸 LLM 编造。
- 生成后将答案句与来源片段做 1:N 溯源绑定 (FR-3.2)。
"""

from __future__ import annotations

import re

from rag.config import Settings
from rag.generation.prompt import SYSTEM_PROMPT, build_prompt
from rag.interfaces.base import LLMClient
from rag.models import Answer, Provenance
from rag.observability import get_logger, get_trace_id
from rag.retrieval.retriever import RetrievalResult

log = get_logger(__name__)

SAFE_FALLBACK_TEXT = "根据现有资料无法可靠回答该问题。"
_SENT_SPLIT = re.compile(r"(?<=[。！？.!?])")
_CITE_RE = re.compile(r"\[(\d+)\]")


class Generator:
    def __init__(self, settings: Settings, llm: LLMClient):
        self.settings = settings
        self.llm = llm

    def generate(self, question: str, retrieval: RetrievalResult) -> Answer:
        trace_id = get_trace_id()

        # 安全通道: 无上下文或置信度过低 -> 硬降级 (FR-3.3)
        if not retrieval.chunks or retrieval.below_threshold:
            log.info("触发安全通道: below_threshold=%s chunks=%d",
                     retrieval.below_threshold, len(retrieval.chunks))
            return Answer(
                text=SAFE_FALLBACK_TEXT,
                confidence=retrieval.confidence,
                sources=[],
                trace_id=trace_id,
                fallback=True,
            )

        prompt = build_prompt(question, retrieval.chunks)
        text = self.llm.generate(prompt, system=SYSTEM_PROMPT).strip()
        if not text:
            return Answer(text=SAFE_FALLBACK_TEXT, confidence=retrieval.confidence,
                          trace_id=trace_id, fallback=True)

        sources = self._bind_provenance(text, retrieval)
        if not sources:
            log.warning("生成结果没有有效引用，触发安全降级")
            return Answer(
                text=SAFE_FALLBACK_TEXT,
                confidence=retrieval.confidence,
                trace_id=trace_id,
                fallback=True,
            )
        return Answer(
            text=text,
            confidence=retrieval.confidence,
            sources=sources,
            trace_id=trace_id,
            fallback=False,
        )

    def _bind_provenance(self, text: str, retrieval: RetrievalResult) -> list[Provenance]:
        """答案句 -> 来源片段 1:N 绑定 (FR-3.2)。

        仅接受答案中的有效 [编号] 引用；缺失或越界引用由调用方安全降级。
        """
        chunks = retrieval.chunks
        sentences = [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]
        prov: list[Provenance] = []
        for idx, sent in enumerate(sentences):
            cited = [int(n) for n in _CITE_RE.findall(sent)]
            targets = []
            for n in cited:
                if 1 <= n <= len(chunks):
                    targets.append(chunks[n - 1])
            for sc in targets:
                prov.append(
                    Provenance(
                        sentence_idx=idx,
                        chunk_id=sc.chunk.chunk_id,
                        doc_id=sc.chunk.doc_id,
                        score=sc.score,
                        location={
                            "source_path": sc.chunk.metadata.get("source_path", ""),
                            "section_path": sc.chunk.metadata.get("section_path", ""),
                            "page": sc.chunk.metadata.get("page"),
                        },
                    )
                )
        return prov
