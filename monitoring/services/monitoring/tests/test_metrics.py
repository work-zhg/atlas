from __future__ import annotations

import pytest
from atlas_monitoring.configs import Definition
from atlas_monitoring.errors import Invalid
from atlas_monitoring.metrics import QueryResult, ResultColumn, Row
from fakes import QUERY, A, B, World, definition


def result(rows: list[Row], *labels: str) -> QueryResult:
    return QueryResult(
        [*(ResultColumn(n, False) for n in labels), ResultColumn("v", True)], rows, 1
    )


async def test_labels_become_columns(world: World) -> None:
    world.counts((A, 120), ({"model": "模型 B"}, 3))
    found = await world.m.prometheus.table(QUERY, "failures")
    assert [(c.name, c.numeric) for c in found.columns] == [
        ("model", False),
        ("provider", False),
        ("failures", True),
    ]
    assert found.rows[0] == {**A, "failures": 120.0}
    assert found.rows[1] == {"model": "模型 B", "provider": "", "failures": 3.0}


@pytest.mark.parametrize(
    ("found", "said"),
    [
        (result([{"model": "A", "v": 1}], "model"), "缺少字段：provider"),
        (
            result([{**A, "node": "n1", "v": 1}], "provider", "model", "node"),
            "未设置为分组字段或数值字段：node",
        ),
        (
            result([{**A, "v": 1}, {**B, "v": 1}, {**A, "v": 2}], "provider", "model"),
            "「供应商甲 / 模型 A」返回多行",
        ),
    ],
)
def test_shape_must_match(found: QueryResult, said: str) -> None:
    with pytest.raises(Invalid) as caught:
        found.shape(["provider", "model"], "v")
    assert said in caught.value.message


def test_definitions_saved_before_sql_was_removed_can_be_read() -> None:
    saved = {**definition().model_dump(mode="json"), "source": "promql", "every_minutes": 5}
    assert Definition.model_validate(saved) == definition()
