"""和界面各写一份的规则：两边跑同一份用例（teamflow/testdata/flow-cases.json）。

不连数据库：目录里建库、清表的夹具在这里换成空的。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from atlas_teamflow.access import Action, ActionPolicy
from atlas_teamflow.structure import FlowStructure
from atlas_teamflow.structure.form import FIELD_TYPES, TYPE_PROPS, RuleTypes

_CASES = json.loads(
    (Path(__file__).resolve().parents[3] / "testdata" / "flow-cases.json").read_text("utf-8")
)

#: 界面上的叫法 → 后端的动作
_ACTIONS = {
    "createTeam": Action.TEAM_CREATE,
    "configTeam": Action.TEAM_CONFIG,
    "configFlow": Action.FLOW_CONFIG,
    "run": Action.PROCESS_RUN,
    "view": Action.PROCESS_VIEW,
}


@pytest.fixture(scope="module", autouse=True)
def _test_database() -> Iterator[None]:
    yield


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    yield


@pytest.mark.parametrize("case", _CASES["deps"], ids=lambda c: c["name"])
def test_steps_decide_who_waits_for_whom(case: dict[str, Any]) -> None:
    flow = FlowStructure({"flow": case["flow"]})
    assert flow.deps() == case["deps"]
    assert flow.roots() == [n for n, ups in case["deps"].items() if not ups]
    for node, above in case["ancestors"].items():
        assert flow.ancestors(node) == set(above)


def _without(step: dict[str, Any], node: str) -> dict[str, Any]:
    if step["type"] == "node":
        return {"type": "node", "id": None if step["id"] == node else step["id"]}
    tracks = [{"nodes": [n for n in t["nodes"] if n != node]} for t in step["tracks"]]
    return {"type": "parallel", "tracks": tracks}


@pytest.mark.parametrize("case", _CASES["remove"], ids=lambda c: c["name"])
def test_a_removed_node_leaves_the_same_steps(case: dict[str, Any]) -> None:
    left = [_without(step, case["id"]) for step in case["flow"]]
    assert FlowStructure.normalized({"flow": left}).raw["flow"] == case["after"]


def test_field_types_and_rule_types() -> None:
    assert {t: sorted(TYPE_PROPS.get(t, {})) for t in FIELD_TYPES} == _CASES["field_props"]
    assert sorted(RuleTypes.known) == _CASES["rule_types"]


def test_what_each_action_needs() -> None:
    assert set(_ACTIONS.values()) == set(Action)
    for name, action in _ACTIONS.items():
        code, level = ActionPolicy.rule(action)
        assert [code, level and level.value] == _CASES["actions"][name]
