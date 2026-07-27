"""Agent 端到端评测 (A8.4)。

对评测集通过 AgentPipeline 计算:
- 路由准确率 (route_acc): 判定意图是否符合期望。
- 护栏合规率 (guard_ok): 环形轮数 <= max_turns, 库外问题降级。
- 工具/降级/内容命中等断言通过率 (assert_pass)。

用法: python -m rag.agent.eval [agent_eval_set.jsonl] [文档路径]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from rag.config import PROJECT_ROOT, get_settings
from rag.container import Container
from rag.models import QueryRequest


def load(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def run_eval(eval_path: Path, doc_path: Path) -> dict:
    settings = get_settings()
    settings.agent.enabled = True
    container = Container(settings)
    version = container.indexing_pipeline().ingest(doc_path)
    ap = container.agent_pipeline(version.index_version)

    cases = load(eval_path)
    total = len(cases)
    route_ok = route_total = 0
    guard_ok = guard_total = 0
    assert_ok = assert_total = 0

    for i, case in enumerate(cases):
        ans = ap.run(QueryRequest(question=case["question"], session_id=f"eval{i}"))

        if "expected_intent" in case:
            route_total += 1
            if ans.route and ans.route.intent.value == case["expected_intent"]:
                route_ok += 1

        if case.get("expected_bounded_turns"):
            guard_total += 1
            if ans.turns <= settings.agent.max_turns:
                guard_ok += 1

        for key, check in (
            ("expect_tool", lambda a: bool(a.tool_calls)),
            ("expect_contains", lambda a: case["expect_contains"] in a.text),
            ("expect_fallback", lambda a: a.fallback),
            ("expect_no_fallback", lambda a: not a.fallback),
        ):
            if key in case:
                assert_total += 1
                try:
                    if check(ans):
                        assert_ok += 1
                except Exception:  # noqa: BLE001
                    pass

    return {
        "total": total,
        "route_acc": route_ok / route_total if route_total else 1.0,
        "guard_ok": guard_ok / guard_total if guard_total else 1.0,
        "assert_pass": assert_ok / assert_total if assert_total else 1.0,
        "detail": {
            "route": f"{route_ok}/{route_total}",
            "guard": f"{guard_ok}/{guard_total}",
            "assert": f"{assert_ok}/{assert_total}",
        },
    }


def main() -> None:
    eval_path = (
        Path(sys.argv[1]) if len(sys.argv) > 1
        else PROJECT_ROOT / "data" / "eval" / "agent_eval_set.jsonl"
    )
    doc_path = Path(sys.argv[2]) if len(sys.argv) > 2 else PROJECT_ROOT / "data" / "raw"
    result = run_eval(eval_path, doc_path)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        f"\n路由准确率={result['route_acc']:.1%}  "
        f"护栏合规率={result['guard_ok']:.1%}  "
        f"断言通过率={result['assert_pass']:.1%}"
    )


if __name__ == "__main__":
    main()
