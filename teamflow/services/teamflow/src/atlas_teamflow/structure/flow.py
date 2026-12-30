from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any, Literal, NotRequired, TypedDict, cast, get_args

from atlas_base import localize
from pydantic import SkipValidation

from ..i18n import t
from . import form as _form
from .form import FormDef, Issue

__all__ = ["FlowStructure", "Issue", "ReviewRule", "StructureOut", "structure_out"]

type ReviewRule = Literal["any", "all"]
RULES: tuple[str, ...] = get_args(ReviewRule.__value__)
NAME_MAX = 32


class NodeStep(TypedDict):
    type: Literal["node"]
    id: str


class Track(TypedDict):
    nodes: list[str]


class ParallelStep(TypedDict):
    type: Literal["parallel"]
    tracks: list[Track]


type Step = NodeStep | ParallelStep


class ReviewSpec(TypedDict):
    """一次评审：哪些角色审、怎么算过。"""

    roles: list[str]
    rule: ReviewRule


class NodeSpec(TypedDict):
    name: str
    instructions: str
    exec_role: str
    admit: ReviewSpec | None
    exit: ReviewSpec


class Structure(TypedDict):
    """一份流程结构，形状见文件开头。"""

    roles: dict[str, str]
    flow: list[Step]
    nodes: dict[str, NodeSpec]
    form: NotRequired[FormDef]


type StructureOut = Annotated[Structure, SkipValidation]


def structure_out(raw: dict[str, Any]) -> Structure:
    return cast("Structure", raw)


def _flow_ids(flow: list[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    for step in flow:
        if step.get("type") == "node":
            out.append(step["id"])
        elif step.get("type") == "parallel":
            for track in step.get("tracks") or []:
                out.extend(track.get("nodes") or [])
    return out


def _review(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    roles = [r for r in raw.get("roles") or [] if isinstance(r, str) and r]
    return {"roles": list(dict.fromkeys(roles)), "rule": raw.get("rule", "any")}


def _exits(step: dict[str, Any]) -> list[str]:
    if step["type"] == "node":
        return [step["id"]]
    return [track["nodes"][-1] for track in step["tracks"] if track["nodes"]]


def _bad_dir_name(name: str) -> bool:
    return "/" in name or "\\" in name or name.startswith(".") or name in ("..", ".")


class FlowStructure:
    def __init__(self, raw: dict[str, Any]) -> None:
        self.raw = raw

    @property
    def form(self) -> _form.FormSpec:
        return _form.FormSpec(self.raw.get("form"))

    @classmethod
    def blank(cls) -> FlowStructure:
        return cls(
            {
                "roles": {},
                "flow": [{"type": "node", "id": "n1"}],
                "nodes": {
                    "n1": {
                        "name": localize(t("structure.firstStep")),
                        "instructions": "",
                        "exec_role": "",
                        "admit": None,
                        "exit": {"roles": [], "rule": "any"},
                    }
                },
                "form": _form.new_form(),
            }
        )

    @classmethod
    def normalized(cls, structure: dict[str, Any]) -> FlowStructure:
        flow: list[dict[str, Any]] = []
        for step in structure.get("flow") or []:
            if not isinstance(step, dict):
                continue
            if step.get("type") == "node" and isinstance(step.get("id"), str):
                flow.append({"type": "node", "id": step["id"]})
            elif step.get("type") == "parallel":
                tracks = [
                    {"nodes": [n for n in (track.get("nodes") or []) if isinstance(n, str)]}
                    for track in step.get("tracks") or []
                    if isinstance(track, dict)
                ]
                tracks = [track for track in tracks if track["nodes"]]
                if len(tracks) == 1:
                    flow.extend({"type": "node", "id": nid} for nid in tracks[0]["nodes"])
                elif len(tracks) >= 2:
                    flow.append({"type": "parallel", "tracks": tracks})
        ids = set(_flow_ids(flow))
        nodes: dict[str, Any] = {}
        for nid, raw in (structure.get("nodes") or {}).items():
            if nid not in ids or not isinstance(raw, dict):
                continue
            nodes[nid] = {
                "name": str(raw.get("name") or "").strip(),
                "instructions": str(raw.get("instructions") or ""),
                "exec_role": str(raw.get("exec_role") or ""),
                "admit": _review(raw.get("admit")),
                "exit": _review(raw.get("exit")) or {"roles": [], "rule": "any"},
            }
        roles = {
            str(k): str(v).strip()
            for k, v in (structure.get("roles") or {}).items()
            if isinstance(k, str) and k
        }
        form = _form.normalize(structure.get("form"), node_ids=_flow_ids(flow))
        return cls({"roles": roles, "flow": flow, "nodes": nodes, "form": form})

    def node_ids(self) -> list[str]:
        return _flow_ids(self.raw.get("flow") or [])

    def deps(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        prev: list[str] = []
        for step in self.raw.get("flow") or []:
            if step["type"] == "node":
                out[step["id"]] = list(prev)
            else:
                for track in step["tracks"]:
                    last = list(prev)
                    for nid in track["nodes"]:
                        out[nid] = last
                        last = [nid]
            prev = _exits(step)
        return out

    def roots(self) -> list[str]:
        return [nid for nid, ups in self.deps().items() if not ups]

    def downstreams(self, nid: str) -> list[str]:
        return [d for d, ups in self.deps().items() if nid in ups]

    def ancestors(self, nid: str) -> set[str]:
        d = self.deps()
        out: set[str] = set()
        stack = list(d.get(nid, []))
        while stack:
            u = stack.pop()
            if u not in out:
                out.add(u)
                stack.extend(d.get(u, []))
        return out

    def descendants(self, nid: str) -> set[str]:
        down: dict[str, list[str]] = defaultdict(list)
        for d, ups in self.deps().items():
            for u in ups:
                down[u].append(d)
        out: set[str] = set()
        stack = list(down.get(nid, []))
        while stack:
            d = stack.pop()
            if d not in out:
                out.add(d)
                stack.extend(down.get(d, []))
        return out

    def exec_roles(self) -> list[str]:
        out: list[str] = []
        for nid in self.node_ids():
            r = ((self.raw.get("nodes") or {}).get(nid) or {}).get("exec_role") or ""
            if r and r not in out:
                out.append(r)
        return out

    def review_roles(self) -> list[str]:
        out: list[str] = []
        for nid in self.node_ids():
            node = (self.raw.get("nodes") or {}).get(nid) or {}
            for key in ("admit", "exit"):
                for r in (node.get(key) or {}).get("roles") or []:
                    if r not in out:
                        out.append(r)
        return out

    def validate(self) -> tuple[list[Issue], list[Issue]]:
        errors: list[Issue] = []
        warnings: list[Issue] = []

        def err(msg: str, node: str | None = None, field: str | None = None) -> None:
            errors.append({"level": "error", "message": msg, "node": node, "field": field})

        def warn(msg: str, node: str | None = None) -> None:
            warnings.append({"level": "warn", "message": msg, "node": node, "field": None})

        flow = self.raw.get("flow") or []
        nodes = self.raw.get("nodes") or {}
        roles = self.raw.get("roles") or {}

        names_seen: dict[str, str] = {}
        for key, name in roles.items():
            if not name:
                err(t("structure.roleNoName", key=key), field="roles")
            elif len(name) > NAME_MAX:
                err(
                    t("structure.roleTooLong", name=name, count=NAME_MAX),
                    field="roles",
                )
            elif name in names_seen:
                err(t("structure.roleRepeated", name=name), field="roles")
            else:
                names_seen[name] = key

        ids = _flow_ids(flow)
        if not ids:
            err(t("structure.noStep"))
        for step in flow:
            if step.get("type") == "parallel":
                tracks = step.get("tracks") or []
                if len(tracks) < 2:
                    err(t("structure.fewTracks"))
                if any(not track.get("nodes") for track in tracks):
                    err(t("structure.emptyTrack"))
            elif step.get("type") != "node":
                err(t("structure.badKind"))
        if len(ids) != len(set(ids)):
            err(t("structure.duplicateId"))
        if errors:
            return self._with_form(ids, errors, warnings)

        upstream = self.deps()
        node_names: dict[str, str] = {}
        for nid in ids:
            node = nodes.get(nid)
            if node is None:
                err(t("structure.noConfig"), nid)
                continue
            name = (node.get("name") or "").strip()
            label = name or nid
            if not name:
                err(t("structure.stepNoName"), nid, "name")
            elif len(name) > NAME_MAX:
                err(t("structure.stepTooLong", count=NAME_MAX), nid, "name")
            elif _bad_dir_name(name):
                err(
                    t(
                        "structure.stepBadName",
                        name=name,
                    ),
                    nid,
                    "name",
                )
            elif name in node_names:
                err(t("structure.stepRepeated", name=name), nid, "name")
            else:
                node_names[name] = nid
            if not (node.get("instructions") or "").strip():
                err(t("structure.noInstructions", label=label), nid, "instructions")
            role = node.get("exec_role") or ""
            if not role:
                err(t("structure.noExecutor", label=label), nid, "exec_role")
            elif role not in roles:
                err(t("structure.executorUnknown", label=label), nid, "exec_role")
            exit_r = node.get("exit") or {}
            if not exit_r.get("roles") or exit_r.get("rule") not in RULES:
                err(t("structure.exitIncomplete", label=label), nid, "exit")
            else:
                missing = [r for r in exit_r["roles"] if r not in roles]
                if missing:
                    err(t("structure.exitRoleUnknown", label=label), nid, "exit")
                if exit_r["rule"] == "all" and len(exit_r["roles"]) > 1:
                    warn(t("structure.exitAll", label=label), nid)
            admit = node.get("admit")
            if admit is not None:
                if not upstream.get(nid):
                    err(t("structure.noUpstream", label=label), nid, "admit")
                elif not admit.get("roles") or admit.get("rule") not in RULES:
                    err(
                        t("structure.entryIncomplete", label=label),
                        nid,
                        "admit",
                    )
                elif any(r not in roles for r in admit["roles"]):
                    err(t("structure.entryRoleUnknown", label=label), nid, "admit")
            elif upstream.get(nid):
                warn(t("structure.noEntry", label=label), nid)
        return self._with_form(ids, errors, warnings)

    def _with_form(
        self, ids: list[str], errors: list[Issue], warnings: list[Issue]
    ) -> tuple[list[Issue], list[Issue]]:
        names = {
            nid: spec["name"]
            for nid, spec in (self.raw.get("nodes") or {}).items()
            if spec.get("name")
        }
        fe, fw = self.form.validate(ids, names)
        return [*errors, *fe], [*warnings, *fw]
