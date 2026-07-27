"""Deterministic RAG release evaluation with enforceable thresholds."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from rag.config import PROJECT_ROOT, Settings, get_settings
from rag.container import Container
from rag.models import QueryRequest


def load_eval_set(path: Path) -> list[dict]:
    cases = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not cases:
        raise ValueError("RAG evaluation set must not be empty")
    for index, case in enumerate(cases, start=1):
        required = (
            ("question",)
            if case.get("expect_fallback")
            else ("question", "expected_keywords", "expected_source_contains")
        )
        missing = [key for key in required if not case.get(key)]
        if missing:
            raise ValueError(f"RAG evaluation case {index} missing: {', '.join(missing)}")
        if (
            "expected_keywords" in case
            and not isinstance(case["expected_keywords"], list)
        ):
            raise ValueError(f"RAG evaluation case {index} expected_keywords must be a list")
    return cases


def run_eval(eval_path: Path, doc_path: Path, settings: Settings | None = None) -> dict:
    active_settings = (settings or get_settings()).model_copy(deep=True)
    container = Container(active_settings)
    try:
        version = container.indexing_pipeline().ingest(doc_path)
        retriever = container.retriever(version.index_version)
        pipeline = container.query_pipeline(version.index_version)
        cases = load_eval_set(eval_path)
        recall_hits = 0
        source_hits = 0
        accuracy_hits = 0
        citation_hits = 0
        answered_count = 0
        no_answer_hits = 0
        no_answer_total = 0
        failures: list[dict] = []

        for index, case in enumerate(cases, start=1):
            question = case["question"]
            if case.get("expect_fallback"):
                no_answer_total += 1
                if container.cache:
                    container.cache.clear()
                answer = pipeline.run(QueryRequest(question=question))
                passed = answer.fallback
                no_answer_hits += int(passed)
                if not passed:
                    failures.append(
                        {
                            "case": index,
                            "question": question,
                            "failed_checks": ["expect_fallback"],
                        }
                    )
                continue

            keywords = case["expected_keywords"]
            expected_source = case["expected_source_contains"]
            retrieval = retriever.retrieve(
                question, index_version=version.index_version
            )
            context = " ".join(item.chunk.text for item in retrieval.chunks)
            keyword_hit = any(keyword in context for keyword in keywords)
            source_hit = any(
                expected_source in str(item.chunk.metadata.get("source_path", ""))
                for item in retrieval.chunks
            )
            recall_hits += int(keyword_hit)
            source_hits += int(source_hit)

            if container.cache:
                container.cache.clear()
            answer = pipeline.run(QueryRequest(question=question))
            accuracy_hit = (
                not answer.fallback
                and any(keyword in answer.text for keyword in keywords)
            )
            citation_hit = (
                not answer.fallback
                and bool(answer.sources)
                and any(
                    expected_source in str(source.location.get("source_path", ""))
                    for source in answer.sources
                )
            )
            accuracy_hits += int(accuracy_hit)
            citation_hits += int(citation_hit)
            answered_count += int(not answer.fallback)

            failed_checks = [
                name
                for name, passed in (
                    ("recall", keyword_hit),
                    ("source_recall", source_hit),
                    ("accuracy", accuracy_hit),
                    ("citation_accuracy", citation_hit),
                )
                if not passed
            ]
            if failed_checks:
                failures.append(
                    {
                        "case": index,
                        "question": question,
                        "failed_checks": failed_checks,
                    }
                )

        total = len(cases)
        answerable_total = total - no_answer_total
        return {
            "total": total,
            "answerable_total": answerable_total,
            "recall": recall_hits / answerable_total if answerable_total else 0.0,
            "source_recall": (
                source_hits / answerable_total if answerable_total else 0.0
            ),
            "accuracy": (
                accuracy_hits / answerable_total if answerable_total else 0.0
            ),
            "citation_accuracy": (
                citation_hits / answered_count if answered_count else 0.0
            ),
            "no_answer_accuracy": (
                no_answer_hits / no_answer_total if no_answer_total else 0.0
            ),
            "detail": {
                "recall": f"{recall_hits}/{answerable_total}",
                "source_recall": f"{source_hits}/{answerable_total}",
                "accuracy": f"{accuracy_hits}/{answerable_total}",
                "citation_accuracy": f"{citation_hits}/{answered_count}",
                "no_answer_accuracy": f"{no_answer_hits}/{no_answer_total}",
            },
            "failures": failures,
        }
    finally:
        container.close()


def threshold_failures(result: dict, settings: Settings) -> list[str]:
    thresholds = settings.evaluation
    checks = (
        ("recall", thresholds.rag_recall_min),
        ("source_recall", thresholds.rag_source_recall_min),
        ("accuracy", thresholds.rag_accuracy_min),
        ("citation_accuracy", thresholds.rag_citation_accuracy_min),
        ("no_answer_accuracy", thresholds.rag_no_answer_accuracy_min),
    )
    return [
        f"{name}={result[name]:.3f} < {minimum:.3f}"
        for name, minimum in checks
        if result[name] < minimum
    ]


def main() -> int:
    eval_path = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else PROJECT_ROOT / "data" / "eval" / "eval_set.jsonl"
    )
    doc_path = (
        Path(sys.argv[2])
        if len(sys.argv) > 2
        else PROJECT_ROOT / "data" / "raw"
    )
    settings = get_settings()
    result = run_eval(eval_path, doc_path, settings)
    failures = threshold_failures(result, settings)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        f"\nRecall={result['recall']:.1%}  "
        f"Source recall={result['source_recall']:.1%}  "
        f"Accuracy={result['accuracy']:.1%}  "
        f"Citation accuracy={result['citation_accuracy']:.1%}  "
        f"No-answer accuracy={result['no_answer_accuracy']:.1%}"
    )
    if failures:
        print("RAG release gate failed: " + "; ".join(failures), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
