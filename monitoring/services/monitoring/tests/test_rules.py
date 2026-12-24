"""触发条件：读、翻成中文、翻成 PromQL、拿一行数算。"""

from __future__ import annotations

import pytest
from atlas_monitoring.rules import ExpressionError, ValueName, holds, parse, to_promql, to_text

COLUMNS = ["model_cost", "model_calls"]
NAMES = {"model_cost": ValueName("模型费用", "元"), "model_calls": ValueName("调用次数", "次")}


def promql(source: str) -> str:
    return to_promql(parse(source, COLUMNS), labels=["d_model"], metric=lambda c: f"biz_{c}")


@pytest.mark.parametrize(
    ("source", "said"),
    [
        ("", "请填写触发条件"),
        ("model_cost", "缺少比较"),
        ("model_cost = 1", "请使用 =="),
        ("cost > 1", "未找到指标「cost」"),
        ("1 > 2", "至少要用到一个指标"),
        ("model_cost > 1 > 2", "不支持连续比较"),
        ("model_cost / 0 > 1", "不能除以 0"),
        ("model_cost / (1 - 1) > 1", "不能除以 0"),
        ("model_cost > 1 and model_calls", "两侧都要是完整的条件"),
        ("(model_cost > 1", "缺少右括号"),
        ("model_cost > 1)", "缺少左括号"),
        ("model_cost >", "条件不完整"),
        ("model_cost > 1 model_calls", "前缺少运算符"),
        ("(model_cost > 1) + 1 > 0", "不能再参与计算"),
        ("model_cost > 1; drop", "「;」前缺少运算符"),
        ("(" * 50 + "model_cost > 1" + ")" * 50, "括号套得太多"),
        ("model_cost > " + "1" * 1000, "最多 1000 个字符"),
    ],
)
def test_mistakes_say_what_is_wrong(source: str, said: str) -> None:
    with pytest.raises(ExpressionError) as caught:
        parse(source, COLUMNS)
    assert said in str(caught.value)


def test_text_for_people() -> None:
    text = to_text(parse("model_cost > 8000 and model_calls > 50000", COLUMNS), NAMES)
    assert text == "模型费用 > 8,000 元 且 调用次数 > 50,000 次"


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ({"model_cost": 30.0, "model_calls": 50.0}, True),
        ({"model_cost": 20.0, "model_calls": 50.0}, False),
        ({"model_cost": 30.0, "model_calls": 0.0}, False),
        ({"model_cost": None, "model_calls": 50.0}, False),
        ({"model_cost": float("nan"), "model_calls": 50.0}, False),
        ({}, False),
    ],
)
def test_division_and_missing_numbers(row: dict[str, float | None], expected: bool) -> None:
    assert holds(parse("model_cost / model_calls > 0.5", COLUMNS), row) is expected


def test_and_binds_tighter_than_or() -> None:
    node = parse("model_cost > 100 or model_cost > 1 and model_calls > 1", COLUMNS)
    assert holds(node, {"model_cost": 200.0, "model_calls": 0.0})
    assert not holds(node, {"model_cost": 50.0, "model_calls": 0.0})


def test_promql_lines_up_the_two_values() -> None:
    cost, calls = "max by (d_model) (biz_model_cost)", "max by (d_model) (biz_model_calls)"
    assert promql("model_cost > 8000") == f"({cost}) > (8000)"
    assert promql("model_cost / model_calls > 0.5") == (
        f"(({cost}) / on (d_model) (({calls}) != 0)) > (0.5)"
    )
    assert " and on (d_model) " in promql("model_cost > 1 and model_calls > 1")
    assert promql("model_cost > -1") == f"({cost}) > (-1)"
