"""共享内核：流程结构的依赖推导和发布校验（纯函数）。"""

from __future__ import annotations

import copy

from atlas_teamflow.structure import FlowStructure
from kit import structure as sample


def test_deps_roots_and_descendants() -> None:
    s = sample()
    assert FlowStructure(s).deps() == {
        "clarify": [],
        "prd": ["clarify"],
        "code": ["prd"],
        "cases": ["prd"],
    }
    assert FlowStructure(s).roots() == ["clarify"]
    assert FlowStructure(s).descendants("clarify") == {"prd", "code", "cases"}
    assert FlowStructure(s).ancestors("code") == {"prd", "clarify"}
    assert sorted(FlowStructure(s).downstreams("prd")) == ["cases", "code"]
    assert FlowStructure(s).exec_roles() == ["pm", "dev", "qa"]


def test_sample_is_valid_and_roles_can_both_execute_and_review() -> None:
    errors, warnings = FlowStructure(sample()).validate()
    assert errors == []
    # PRD 没配准入：上游准出后直接开工（只提示）
    assert [w["node"] for w in warnings if w["field"] != "form"] == ["prd"]
    # 没有表单字段：只提示（流程页不显示表单）
    assert [w["field"] for w in warnings if w["node"] is None] == ["form"]


def test_validation_errors() -> None:
    s = copy.deepcopy(sample())
    s["nodes"]["clarify"]["admit"] = {"roles": ["pm"], "rule": "any"}
    s["nodes"]["prd"]["name"] = "需求澄清"
    s["nodes"]["code"]["exec_role"] = "ghost"
    s["nodes"]["cases"]["instructions"] = ""
    s["nodes"]["cases"]["exit"] = {"roles": [], "rule": "any"}
    errors, _ = FlowStructure(s).validate()
    fields = {(e["node"], e["field"]) for e in errors}
    assert ("clarify", "admit") in fields  # 没有上游的节点不能配准入
    assert ("prd", "name") in fields  # 节点名重复（也是目录名）
    assert ("code", "exec_role") in fields  # 角色不在角色表里
    assert ("cases", "instructions") in fields
    assert ("cases", "exit") in fields


def test_node_name_is_a_directory_name() -> None:
    s = copy.deepcopy(sample())
    s["nodes"]["prd"]["name"] = "a/b"
    errors, _ = FlowStructure(s).validate()
    assert any(e["node"] == "prd" and e["field"] == "name" for e in errors)


def test_normalize_drops_empty_tracks_and_orphans() -> None:
    raw = {
        "roles": {"pm": "产品"},
        "flow": [
            {"type": "node", "id": "a"},
            {"type": "parallel", "tracks": [{"nodes": ["b"]}, {"nodes": []}]},
        ],
        "nodes": {"a": {"name": "A"}, "b": {"name": "B"}, "zombie": {"name": "Z"}},
    }
    s = FlowStructure.normalized(raw).raw
    assert s["flow"] == [{"type": "node", "id": "a"}, {"type": "node", "id": "b"}]
    assert set(s["nodes"]) == {"a", "b"}
