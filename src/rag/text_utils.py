"""文本工具: 统一分词。

中文无空格, CJK 按字切分才能有效重叠匹配 (Embedding/BM25/Reranker/MMR 共用)。
"""

from __future__ import annotations

import re

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    text = text.lower()
    tokens = _CJK_RE.findall(text)
    tokens.extend(_LATIN_RE.findall(text))
    return tokens
