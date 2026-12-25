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
    assert [w["node"] for w in warnings if w["field"] != "form"] == ["prd"]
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
    assert ("clarify", "admit") in fields
    assert ("prd", "name") in fields
    assert ("code", "exec_role") in fields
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
