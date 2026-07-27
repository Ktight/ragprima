"""评测脚本 (M8.2-M8.3 / NFR-6)。

对评测集计算:
- 召回率(Recall): 检索 Top-K 是否命中期望来源/关键词。
- 准确率(Accuracy): 最终答案是否包含期望关键词 (非兜底)。

用法: python -m rag.eval [eval_set.jsonl] [文档路径]
默认使用 data/eval/eval_set.jsonl 与 data/raw。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from rag.config import PROJECT_ROOT, get_settings
from rag.container import Container
from rag.models import QueryRequest


def load_eval_set(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run_eval(eval_path: Path, doc_path: Path) -> dict:
    settings = get_settings()
    container = Container(settings)
    version = container.indexing_pipeline().ingest(doc_path)
    retriever = container.retriever(version.index_version)
    pipeline = container.query_pipeline(version.index_version)

    cases = load_eval_set(eval_path)
    recall_hits = 0
    accuracy_hits = 0
    total = len(cases)

    for case in cases:
        q = case["question"]
        keywords = case.get("expected_keywords", [])
        # 召回: 检索结果文本命中任一关键词
        retrieval = retriever.retrieve(q, index_version=version.index_version)
        ctx = " ".join(sc.chunk.text for sc in retrieval.chunks)
        if any(kw in ctx for kw in keywords):
            recall_hits += 1
        # 准确: 最终答案 (可能命中缓存) 命中关键词且非兜底
        if container.cache:
            container.cache.clear()
        ans = pipeline.run(QueryRequest(question=q))
        if not ans.fallback and any(kw in ans.text for kw in keywords):
            accuracy_hits += 1

    return {
        "total": total,
        "recall": recall_hits / total if total else 0.0,
        "accuracy": accuracy_hits / total if total else 0.0,
        "recall_hits": recall_hits,
        "accuracy_hits": accuracy_hits,
    }


def main() -> None:
    eval_path = Path(sys.argv[1]) if len(sys.argv) > 1 else PROJECT_ROOT / "data" / "eval" / "eval_set.jsonl"
    doc_path = Path(sys.argv[2]) if len(sys.argv) > 2 else PROJECT_ROOT / "data" / "raw"
    result = run_eval(eval_path, doc_path)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\n召回率 Recall = {result['recall']:.1%}  准确率 Accuracy = {result['accuracy']:.1%}")


if __name__ == "__main__":
    main()
