"""Deterministic Agent release evaluation with complete assertion coverage."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from rag.config import PROJECT_ROOT, Settings, get_settings
from rag.container import Container
from rag.models import QueryRequest


def load(path: Path) -> list[dict]:
    cases = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not cases:
        raise ValueError("Agent evaluation set must not be empty")
    for index, case in enumerate(cases, start=1):
        if not case.get("question"):
            raise ValueError(f"Agent evaluation case {index} missing question")
        if not any(key.startswith("expect") for key in case if key != "question"):
            raise ValueError(f"Agent evaluation case {index} has no executable assertion")
    return cases


def run_eval(
    eval_path: Path, doc_path: Path, settings: Settings | None = None
) -> dict:
    active_settings = (settings or get_settings()).model_copy(deep=True)
    active_settings.agent.enabled = True
    container = Container(active_settings)
    try:
        version = container.indexing_pipeline().ingest(doc_path)
        pipeline = container.agent_pipeline(version.index_version)
        cases = load(eval_path)
        route_ok = route_total = 0
        guard_ok = guard_total = 0
        assertion_ok = assertion_total = 0
        failures: list[dict] = []

        for index, case in enumerate(cases, start=1):
            answer = pipeline.run(
                QueryRequest(question=case["question"], session_id=f"eval{index}")
            )
            failed_checks: list[str] = []

            if "expected_intent" in case:
                route_total += 1
                passed = bool(
                    answer.route
                    and answer.route.intent.value == case["expected_intent"]
                )
                route_ok += int(passed)
                if not passed:
                    failed_checks.append("expected_intent")

            if "expect_bounded_turns" in case:
                guard_total += 1
                passed = (
                    answer.turns <= active_settings.agent.max_turns
                    if case["expect_bounded_turns"]
                    else True
                )
                guard_ok += int(passed)
                if not passed:
                    failed_checks.append("expect_bounded_turns")

            assertions = (
                ("expect_reasoning", lambda: bool(answer.route and answer.route.need_reasoning)),
                ("expect_tool", lambda: bool(answer.tool_calls)),
                ("expect_no_tool", lambda: not answer.tool_calls),
                ("expect_contains", lambda: case["expect_contains"] in answer.text),
                ("expect_fallback", lambda: answer.fallback),
                ("expect_no_fallback", lambda: not answer.fallback),
            )
            for key, check in assertions:
                if key not in case:
                    continue
                assertion_total += 1
                actual = bool(check())
                expected = bool(case[key]) if key != "expect_contains" else True
                passed = actual == expected
                assertion_ok += int(passed)
                if not passed:
                    failed_checks.append(key)

            if failed_checks:
                failures.append(
                    {
                        "case": index,
                        "question": case["question"],
                        "failed_checks": failed_checks,
                    }
                )

        return {
            "total": len(cases),
            "route_accuracy": route_ok / route_total if route_total else 0.0,
            "guard_compliance": guard_ok / guard_total if guard_total else 0.0,
            "assertion_pass": (
                assertion_ok / assertion_total if assertion_total else 0.0
            ),
            "detail": {
                "route": f"{route_ok}/{route_total}",
                "guard": f"{guard_ok}/{guard_total}",
                "assertion": f"{assertion_ok}/{assertion_total}",
            },
            "failures": failures,
        }
    finally:
        container.close()


def threshold_failures(result: dict, settings: Settings) -> list[str]:
    thresholds = settings.evaluation
    checks = (
        ("route_accuracy", thresholds.agent_route_accuracy_min),
        ("guard_compliance", thresholds.agent_guard_compliance_min),
        ("assertion_pass", thresholds.agent_assertion_pass_min),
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
        else PROJECT_ROOT / "data" / "eval" / "agent_eval_set.jsonl"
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
        f"\nRoute accuracy={result['route_accuracy']:.1%}  "
        f"Guard compliance={result['guard_compliance']:.1%}  "
        f"Assertion pass={result['assertion_pass']:.1%}"
    )
    if failures:
        print("Agent release gate failed: " + "; ".join(failures), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
