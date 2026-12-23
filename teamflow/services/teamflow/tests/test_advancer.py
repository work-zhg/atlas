"""推进规则里不连库的部分：哪些节点该开工、哪些该开准入评审。"""

from __future__ import annotations

from typing import Any

from atlas_teamflow.process.advancer import Run, ready_nodes
from atlas_teamflow.process.models import Process, ProcessNode
from atlas_teamflow.structure import FlowStructure

DEPS = {"a": [], "b": ["a"], "c": ["a"], "d": ["b", "c"]}


def ready(monkeypatch: Any, admit: set[str], **status: str) -> tuple[list[str], list[str]]:
    monkeypatch.setattr(FlowStructure, "deps", lambda _: DEPS)
    nodes = {n: ProcessNode(node_id=n, status=status.get(n, "pending")) for n in DEPS}
    spec = {"nodes": {n: {"admit": {"roles": ["r"]} if n in admit else None} for n in DEPS}}
    run = Run(Process(), spec, table=None, nodes=nodes)  # type: ignore[arg-type]
    starting, admitting = ready_nodes(run)
    return [n.node_id for n in starting], [n.node_id for n in admitting]


def test_first_node_waits_for_a_person(monkeypatch: Any) -> None:
    assert ready(monkeypatch, set()) == ([], [])


def test_branches_start_together_and_admission_opens_a_review(monkeypatch: Any) -> None:
    assert ready(monkeypatch, {"c"}, a="exited") == (["b"], ["c"])


def test_join_waits_for_every_upstream(monkeypatch: Any) -> None:
    assert ready(monkeypatch, set(), a="passed", b="exited", c="working") == ([], [])
    assert ready(monkeypatch, set(), a="passed", b="exited", c="passed") == (["d"], [])


def test_returned_node_restarts_without_admission_when_upstreams_already_passed(
    monkeypatch: Any,
) -> None:
    assert ready(monkeypatch, {"b"}, a="passed", b="returned", c="working") == (["b"], [])
    assert ready(monkeypatch, {"b"}, a="exited", b="returned", c="working") == ([], ["b"])
