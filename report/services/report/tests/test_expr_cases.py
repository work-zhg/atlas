"""指标公式：和界面上的编辑器跑同一份用例（report/testdata/expr-cases.json）。

不连数据库：目录里建库、清表的夹具在这里换成空的。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from atlas_report.datasets import ExprError, MetricExpr

_CASES = json.loads(
    (Path(__file__).resolve().parents[3] / "testdata" / "expr-cases.json").read_text("utf-8")
)


@pytest.fixture(scope="module", autouse=True)
def _database() -> Iterator[None]:
    yield


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    yield


@dataclass(frozen=True)
class _Field:
    code: str
    label: str
    kind: str
    db_type: str = "numeric"


_FIELDS = [_Field(**f) for f in _CASES["fields"]]


@pytest.mark.parametrize("case", _CASES["ok"], ids=lambda c: c["src"])
def test_accepted(case: dict[str, Any]) -> None:
    expr = MetricExpr.parse(case["src"], _FIELDS)
    assert list(expr.cols) == case["cols"]
    assert list(expr.warnings) == case["warnings"]


@pytest.mark.parametrize("case", _CASES["bad"], ids=lambda c: c["src"])
def test_rejected_with_the_same_words(case: dict[str, Any]) -> None:
    with pytest.raises(ExprError) as e:
        MetricExpr.parse(case["src"], _FIELDS)
    assert (e.value.message, e.value.pos) == (case["error"], case["pos"])
