from __future__ import annotations

import pytest
from atlas_monitoring.rules import ColumnKind, ExpressionError, RuleDef, condition_text
from atlas_monitoring.rules.engines import alerting_expression
from atlas_monitoring.rules.evaluate import holds
from atlas_monitoring.rules.syntax import parse

KINDS = {"cost": ColumnKind.NUMBER, "calls": ColumnKind.NUMBER, "部门": ColumnKind.TEXT}
ROW = {"cost": 80, "calls": 4, "部门": "研发部"}


@pytest.mark.parametrize(
    ("said", "holds_now"),
    [
        ("cost > 50", True),
        ("cost / calls >= 20 and calls > 10", False),
        ("(cost - 10) * 2 == 140 or calls < 1", True),
        ("部门 == '研发部' and cost > 1", True),
        ("部门 != '研发部'", False),
        ("cost > calls * 30", False),
    ],
)
def test_what_holds(said: str, holds_now: bool) -> None:
    assert holds(parse(said, KINDS), ROW) is holds_now
    assert holds(parse(said, KINDS), {**ROW, "cost": None, "calls": None, "部门": None}) is False


@pytest.mark.parametrize(
    "said",
    [
        "",
        "cost",
        "cost = 1",
        "cost > ",
        "(cost > 1",
        "cost > 1)",
        "1 < cost < 3",
        "price > 1",
        "部门 > '研发部'",
        "部门 == 1",
        "cost == '1'",
        "部门 + 1 > 2",
        "cost > 1 and calls",
        "cost / 0 > 1",
        "cost > 1; DROP TABLE x",
        "__import__('os') == 'x'",
        "'a' == 'a'",
        "1 > 0",
        f"{'(' * 60}cost > 1{')' * 60}",
    ],
)
def test_what_cannot_be_read(said: str) -> None:
    with pytest.raises(ExpressionError):
        parse(said, KINDS)


def _promql(when: str, **more: object) -> str:
    columns = [{"name": "value"}, {"name": "node", "kind": "text"}]
    given = {"query": "up{x='1'} # 注释", "columns": columns, "conditions": [{"when": when}]}
    d = RuleDef.model_validate({**given, **more})
    return alerting_expression(d, 0)


def test_metric_conditions_go_to_prometheus() -> None:
    assert _promql("value > 80") == "(up{x='1'} # 注释\n) > 80"
    said = _promql("value > 80 and node == 'a\"b'")
    assert " and " in said and 'a\\"b' in said


def test_how_a_condition_is_said() -> None:
    d = RuleDef.model_validate(
        {
            "columns": [{"name": "cost", "title": "今日费用", "unit": "元"}],
            "conditions": [{"when": "cost >= 1200.5 and (cost < 3000 or cost != 5)"}],
        }
    )
    said = condition_text(d, d.conditions[0])
    assert str(said) == "今日费用 ≥ 1,200.5 元 且 （今日费用 < 3,000 元 或 今日费用 ≠ 5 元）"
