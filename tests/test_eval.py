"""M8 评测测试: 评测脚本可跑出召回率/准确率。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rag.agent.eval import run_eval as run_agent_eval
from rag.agent.eval import threshold_failures as agent_threshold_failures
from rag.config import Settings
from rag.eval import load_eval_set, run_eval, threshold_failures

EVAL = Path(__file__).resolve().parents[1] / "data" / "eval" / "eval_set.jsonl"
DOC = Path(__file__).resolve().parents[1] / "data" / "raw" / "sample.md"


def test_run_eval_metrics(tmp_path):
    settings = Settings()
    settings.storage.metadata_db = tmp_path / "meta.db"
    result = run_eval(EVAL, DOC, settings)
    assert result["total"] == 21
    assert result["recall"] >= 0.8  # mock 下召回应很高
    assert result["source_recall"] == 1.0
    assert result["citation_accuracy"] == 1.0
    assert result["no_answer_accuracy"] == 1.0
    assert threshold_failures(result, settings) == []


def test_eval_rejects_empty_or_incomplete_dataset(tmp_path):
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="must not be empty"):
        load_eval_set(empty)

    incomplete = tmp_path / "incomplete.jsonl"
    incomplete.write_text(json.dumps({"question": "q"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing"):
        load_eval_set(incomplete)


def test_agent_eval_zero_denominators_are_not_perfect(tmp_path):
    eval_path = tmp_path / "agent.jsonl"
    eval_path.write_text(
        json.dumps({"question": "你好", "expect_no_fallback": True}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    doc = tmp_path / "doc.md"
    doc.write_text("# 手册\n\n内容。\n", encoding="utf-8")
    settings = Settings()
    settings.storage.metadata_db = tmp_path / "meta.db"
    result = run_agent_eval(eval_path, doc, settings)
    assert result["route_accuracy"] == 0.0
    assert result["guard_compliance"] == 0.0
    assert result["assertion_pass"] == 1.0


def test_release_thresholds_report_every_failed_metric():
    settings = Settings()
    rag_failures = threshold_failures(
        {
            "recall": 0.0,
            "source_recall": 0.0,
            "accuracy": 0.0,
            "citation_accuracy": 0.0,
            "no_answer_accuracy": 0.0,
        },
        settings,
    )
    agent_failures = agent_threshold_failures(
        {
            "route_accuracy": 0.0,
            "guard_compliance": 0.0,
            "assertion_pass": 0.0,
        },
        settings,
    )
    assert len(rag_failures) == 5
    assert len(agent_failures) == 3
