"""M8 评测测试: 评测脚本可跑出召回率/准确率。"""

from __future__ import annotations

from pathlib import Path

from rag.config import get_settings
from rag.eval import run_eval

EVAL = Path(__file__).resolve().parents[1] / "data" / "eval" / "eval_set.jsonl"
DOC = Path(__file__).resolve().parents[1] / "data" / "raw" / "sample.md"


def test_run_eval_metrics(tmp_path):
    settings = get_settings()
    settings.storage.metadata_db = tmp_path / "meta.db"
    result = run_eval(EVAL, DOC)
    assert result["total"] == 20
    assert result["recall"] >= 0.8  # mock 下召回应很高
    assert 0.0 <= result["accuracy"] <= 1.0
