"""预检索 (M3.1 / FR-2.1, ragmerge §3.1)。

- 查询改写: 生成多路同义扩写增加召回面。
- 元数据条件抽取: 从问句抽取过滤条件 (如 '去年' -> 时间过滤)。
- 意图路由: 判断 '总结' 类 vs '定位' 类。
本阶段用轻量规则实现, 阶段二可替换为 LLM 改写。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum


class QueryIntent(str, Enum):
    SUMMARY = "summary"  # 总结全文 -> 倾向父块/摘要
    LOOKUP = "lookup"  # 定位细节 -> 子块精确


_SUMMARY_KW = ("总结", "概述", "整体", "全文", "综述", "汇总")


@dataclass
class PreparedQuery:
    original: str
    rewrites: list[str] = field(default_factory=list)
    intent: QueryIntent = QueryIntent.LOOKUP
    filters: dict = field(default_factory=dict)

    @property
    def all_queries(self) -> list[str]:
        return [self.original, *self.rewrites]


def prepare_query(question: str) -> PreparedQuery:
    intent = QueryIntent.SUMMARY if any(k in question for k in _SUMMARY_KW) else QueryIntent.LOOKUP
    return PreparedQuery(
        original=question,
        rewrites=_rewrite(question),
        intent=intent,
        filters=_extract_filters(question),
    )


def _rewrite(question: str) -> list[str]:
    """轻量规则扩写: 去疑问词 + 关键词提取。真实场景用 LLM 多路改写。"""
    stripped = re.sub(r"[?？。.！!，,]", "", question)
    variants = []
    core = re.sub(r"^(请问|如何|怎么|什么是|怎样|是否)", "", stripped).strip()
    if core and core != stripped:
        variants.append(core)
    return variants


def _extract_filters(question: str) -> dict:
    filters: dict = {}
    m = re.search(r"(20\d{2})\s*年", question)
    if m:
        filters["year"] = m.group(1)
    return filters
