"""稀疏索引 (BM25) 实现 (M2.3)。

内置纯 Python BM25 (无依赖), 支持 tenant_id + index_version 过滤。
捕捉精确关键词命中, 与密集向量互补 (ragmerge §2.3)。
"""

from __future__ import annotations

import math
from collections import Counter

from rag.interfaces.base import SparseIndex
from rag.models import Chunk, ScoredChunk
from rag.text_utils import tokenize as _tokenize


class BM25SparseIndex(SparseIndex):
    """经典 BM25 (k1=1.5, b=0.75)。"""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self._chunks: list[Chunk] = []
        self._tokens: list[list[str]] = []
        self._df: Counter = Counter()
        self._avgdl: float = 0.0

    def add(self, chunks: list[Chunk]) -> None:
        for chunk in chunks:
            toks = _tokenize(chunk.text)
            self._chunks.append(chunk)
            self._tokens.append(toks)
            for term in set(toks):
                self._df[term] += 1
        self._recompute_avgdl()

    def _recompute_avgdl(self) -> None:
        if self._tokens:
            self._avgdl = sum(len(t) for t in self._tokens) / len(self._tokens)

    def _idf(self, term: str) -> float:
        n = len(self._chunks)
        df = self._df.get(term, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def query(
        self,
        query: str,
        top_n: int,
        tenant_id: str = "default",
        index_version: str | None = None,
    ) -> list[ScoredChunk]:
        q_terms = _tokenize(query)
        results: list[ScoredChunk] = []
        for chunk, toks in zip(self._chunks, self._tokens):
            if chunk.tenant_id != tenant_id:
                continue
            if index_version is not None and chunk.index_version != index_version:
                continue
            score = self._score(q_terms, toks)
            if score > 0:
                results.append(ScoredChunk(chunk=chunk, score=score, source="sparse"))
        results.sort(key=lambda s: s.score, reverse=True)
        return results[:top_n]

    def _score(self, q_terms: list[str], doc_tokens: list[str]) -> float:
        if not doc_tokens:
            return 0.0
        freq = Counter(doc_tokens)
        dl = len(doc_tokens)
        score = 0.0
        for term in q_terms:
            if term not in freq:
                continue
            tf = freq[term]
            idf = self._idf(term)
            denom = tf + self.k1 * (1 - self.b + self.b * dl / (self._avgdl or 1.0))
            score += idf * (tf * (self.k1 + 1)) / denom
        return score

    def delete_version(self, index_version: str) -> None:
        kept = [
            (c, t)
            for c, t in zip(self._chunks, self._tokens)
            if c.index_version != index_version
        ]
        self._chunks = [c for c, _ in kept]
        self._tokens = [t for _, t in kept]
        self._df = Counter()
        for toks in self._tokens:
            for term in set(toks):
                self._df[term] += 1
        self._recompute_avgdl()


def build_sparse_index(settings) -> SparseIndex:
    return BM25SparseIndex()
