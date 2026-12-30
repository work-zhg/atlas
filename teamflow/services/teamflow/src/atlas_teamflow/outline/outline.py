from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import replace
from itertools import count, groupby
from typing import Any, cast

from atlas_base import LOCALES, localize

from ..errors import Invalid
from ..i18n import t
from ..structure import FlowStructure
from ..structure.form import FieldSpec, Issue, new_form
from .shapes import (
    Applied,
    ContentOut,
    FieldIn,
    FieldOutlineOut,
    OutlineEdit,
    PlaceIn,
    ProblemOut,
    StageFieldsOut,
    StepIn,
    StepOut,
)

__all__ = ["Outline"]

_TRACK = re.compile(r"^(\d+)-(\d+)$")
_START = t("stage.start")
_FIELD_SETTINGS = (
    "type", "help", "options", "unit", "min", "max", "precision", "max_length", "multiple",
    "default",
)  # fmt: skip


def _is_start(name: str) -> bool:
    return name.strip().casefold() in {localize(_START, code).casefold() for code in LOCALES}


def _free(prefix: str, used: Collection[str]) -> str:
    return next(key for n in count(len(used) + 1) if (key := f"{prefix}{n}") not in used)


def _twice(names: Iterable[str]) -> list[str]:
    return [name for name, times in Counter(n for n in names if n).items() if times > 1]


class Outline:
    def __init__(
        self,
        structure: dict[str, Any] | None = None,
        *,
        published: Mapping[str, Any] | None = None,
        roles_given: Collection[str] = (),
    ) -> None:
        raw = structure or {"roles": {}, "flow": [], "nodes": {}, "form": new_form()}
        self.structure = copy.deepcopy(raw)
        self.structure["form"] = self.structure.get("form") or new_form()
        old_roles = (published or {}).get("roles") or {}
        self._roles_before = {name: key for key, name in old_roles.items()}
        self._roles_taken = {*old_roles, *roles_given}

    @property
    def _nodes(self) -> dict[str, dict[str, Any]]:
        return cast("dict[str, dict[str, Any]]", self.structure["nodes"])

    @property
    def _roles(self) -> dict[str, str]:
        return cast("dict[str, str]", self.structure["roles"])

    @property
    def _form(self) -> dict[str, Any]:
        return cast("dict[str, Any]", self.structure["form"])

    def _ids(self) -> list[str]:
        return FlowStructure(self.structure).node_ids()

    def _name(self, node_id: str) -> str:
        return str((self._nodes.get(node_id) or {}).get("name") or "")

    def _tracks(self) -> dict[str, str]:
        out: dict[str, str] = {}
        groups = (step for step in self.structure["flow"] if step.get("type") == "parallel")
        for group, step in enumerate(groups, 1):
            for line, track in enumerate(step["tracks"], 1):
                out |= dict.fromkeys(track["nodes"], f"{group}-{line}")
        return out

    def content(self) -> ContentOut:
        tracks = self._tracks()
        out: ContentOut = {
            "steps": [self._step_out(nid, tracks.get(nid)) for nid in self._ids()],
            "fields": [self._field_out(raw) for raw in self._form["fields"]],
        }
        if limited := list(self._limited()):
            out["editable_only"] = limited
        used = self._used_roles()
        if unused := [name for key, name in self._roles.items() if key not in used]:
            out["unused_roles"] = unused
        return out

    def _step_out(self, nid: str, track: str | None) -> StepOut:
        node = self._nodes.get(nid) or {}
        leave = node.get("exit") or {}
        out: StepOut = {
            "name": self._name(nid),
            "role": self._roles.get(node.get("exec_role") or "", ""),
            "instructions": node.get("instructions") or "",
            "reviewers": self._role_names(leave.get("roles") or []),
            "review_rule": leave.get("rule") or "any",
        }
        if track:
            out["track"] = track
        if entry := node.get("admit"):
            out["entry_reviewers"] = self._role_names(entry.get("roles") or [])
            out["entry_rule"] = entry.get("rule") or "any"
        return out

    def _role_names(self, keys: Iterable[str]) -> list[str]:
        return [self._roles.get(key, key) for key in keys]

    def _field_out(self, raw: dict[str, Any]) -> FieldOutlineOut:
        shown = {k: v for k, v in raw.items() if k not in ("key", "label") and v not in (None, "")}
        return cast(
            "FieldOutlineOut",
            {
                "name": raw["label"],
                **shown,
                "required_at": [
                    self._stage_name(rule)
                    for rule in self._rules("required")
                    if raw["key"] in rule["fields"]
                ],
            },
        )

    def _stage_name(self, rule: Mapping[str, Any]) -> str:
        return localize(_START) if rule["stage"] == "start" else self._name(rule["node"])

    def _rules(self, kind: str) -> list[dict[str, Any]]:
        return [
            r for r in self._form["rules"] if r.get("type") == kind and r.get("stage") is not None
        ]

    def _limited(self) -> Iterator[StageFieldsOut]:
        labels = {f["key"]: f["label"] for f in self._form["fields"]}
        for rule in self._rules("editable"):
            fields = [labels[key] for key in rule["fields"] if key in labels]
            yield {"step": self._stage_name(rule), "fields": fields}

    def _used_roles(self) -> set[str]:
        flow = FlowStructure(self.structure)
        return {*flow.exec_roles(), *flow.review_roles()}

    def problems(self) -> list[ProblemOut]:
        errors, warnings = FlowStructure(self.structure).validate()
        return [self._problem(issue) for issue in (*errors, *warnings)]

    def _problem(self, issue: Issue) -> ProblemOut:
        out: ProblemOut = {"level": issue["level"], "message": issue["message"]}
        if node := issue["node"]:
            nth = self._ids().index(node) + 1
            out["step"] = self._name(node) or localize(t("outline.nthStep", nth=nth))
        if key := issue.get("form_field"):
            labels = {f["key"]: f["label"] for f in self._form["fields"]}
            out["field"] = labels.get(key) or key
        return out

    def apply(self, edit: OutlineEdit) -> Applied:
        self._check_clear()
        used = self._used_roles()
        self._rename_roles(edit)
        known = {self._name(nid): nid for nid in self._ids()}
        added = self._write_steps(edit.steps, known)
        removed = self._arrange(edit, known, added)
        self._write_fields(edit, known)
        idle = used - self._used_roles()
        gone = [self._roles.pop(key) for key in list(self._roles) if key in idle]
        self.structure = FlowStructure.normalized(self.structure).raw
        self._check_distinct()
        return {"removed_steps": removed, "removed_roles": gone}

    def _check_clear(self) -> None:
        names = [self._name(nid) for nid in self._ids()]
        repeated = _twice(names)
        unclear = [i for i, name in enumerate(names, 1) if not name or name in repeated]
        if unclear:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.stepsUnclear", steps=unclear))
        self._check_distinct()

    def _check_distinct(self) -> None:
        for names in (
            [self._name(nid) for nid in self._ids()],
            list(self._roles.values()),
            [f["label"] for f in self._form["fields"]],
        ):
            if repeated := _twice(names):
                raise Invalid("OUTLINE_UNCLEAR", t("outline.nameTwice", names=repeated))

    def _rename_roles(self, edit: OutlineEdit) -> None:
        keys = {name: key for key, name in self._roles.items()}
        for change in edit.rename_roles:
            if (key := keys.get(change.name.strip())) is None:
                raise Invalid("OUTLINE_UNKNOWN", t("outline.noRole", role=change.name))
            self._roles[key] = change.new_name.strip()

    def _role(self, name: str) -> str:
        name = name.strip()
        for key, known in self._roles.items():
            if known == name:
                return key
        key = self._roles_before.get(name, "")
        if not key or key in self._roles:
            key = _free("r", {*self._roles, *self._roles_taken})
        self._roles[key] = name
        return key

    def _role_keys(self, names: list[str] | None) -> list[str]:
        return [self._role(name) for name in names or [] if name.strip()]

    def _write_steps(self, steps: list[StepIn], known: dict[str, str]) -> list[StepIn]:
        added: list[StepIn] = []
        seen: set[str] = set()
        renamed: dict[str, str] = {}
        for step in steps:
            name = step.name.strip()
            if not name:
                raise Invalid("OUTLINE_UNCLEAR", t("outline.stepNoName"))
            if name in seen:
                raise Invalid("OUTLINE_UNCLEAR", t("outline.nameTwice", names=[name]))
            seen.add(name)
            nid = known.get(name)
            if nid is None:
                nid = _free("n", self._nodes)
                known[name] = nid
                self._nodes[nid] = _blank(name)
                added.append(step)
                if step.role and step.reviewers is None:
                    self._nodes[nid]["exit"]["roles"] = [self._role(step.role)]
            self._write_step(self._nodes[nid], step)
            if new_name := (step.new_name or "").strip():
                self._nodes[nid]["name"] = new_name
                renamed[new_name] = nid
        known |= renamed
        return added

    def _write_step(self, node: dict[str, Any], step: StepIn) -> None:
        if (step.role or "").strip():
            node["exec_role"] = self._role(step.role or "")
        if (step.instructions or "").strip():
            node["instructions"] = step.instructions
        if reviewers := self._role_keys(step.reviewers):
            node["exit"]["roles"] = reviewers
        if step.review_rule:
            node["exit"]["rule"] = step.review_rule
        if step.entry_reviewers is not None:
            entry = self._role_keys(step.entry_reviewers)
            node["admit"] = {"roles": entry, "rule": "any"} if entry else None
        if step.entry_rule and node["admit"]:
            node["admit"]["rule"] = step.entry_rule

    def _arrange(
        self, edit: OutlineEdit, known: Mapping[str, str], added: list[StepIn]
    ) -> list[str]:
        before = self._ids()
        order = edit.order
        if order is None and not before:
            order = [PlaceIn(step=s.name, track=s.track) for s in edit.steps]
        if order is None:
            self._check_no_moves(edit.steps, known, added)
            return []
        places = [(self._placed(place, known), place.track) for place in order]
        ids = [nid for nid, _ in places]
        if repeated := [self._name(nid) for nid, times in Counter(ids).items() if times > 1]:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.orderTwice", steps=repeated))
        if left := [s.name for s in added if known[s.name.strip()] not in ids]:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.orderMissing", steps=left))
        self.structure["flow"] = _flow(places)
        removed = [self._name(nid) for nid in before if nid not in ids]
        for nid in set(before) - set(ids):
            del self._nodes[nid]
        said = {known[s.name.strip()] for s in edit.steps if s.entry_reviewers}
        for nid in FlowStructure(self.structure).roots():
            if nid not in said:
                self._nodes[nid]["admit"] = None
        return removed

    def _placed(self, place: PlaceIn, known: Mapping[str, str]) -> str:
        nid = known.get(place.step.strip())
        if nid is None:
            raise Invalid("OUTLINE_UNKNOWN", t("outline.noStep", step=place.step))
        return nid

    def _check_no_moves(
        self, steps: list[StepIn], known: Mapping[str, str], added: list[StepIn]
    ) -> None:
        if added:
            names = [s.name for s in added]
            raise Invalid("OUTLINE_UNKNOWN", t("outline.newNeedsOrder", steps=names))
        now = self._tracks()
        placed = [(s.name, s.track, now.get(known[s.name.strip()])) for s in steps]
        if moved := [name for name, track, at in placed if track and track != at]:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.moveNeedsOrder", steps=moved))

    def _write_fields(self, edit: OutlineEdit, known: Mapping[str, str]) -> None:
        fields: list[dict[str, Any]] = self._form["fields"]
        by_name = {f["label"]: f for f in fields}
        for name in edit.remove_fields:
            field = by_name.pop(name.strip(), None)
            if field is None:
                raise Invalid("OUTLINE_UNKNOWN", t("outline.noField", field=name))
            fields.remove(field)
            self._require(field["key"], [])
            for rule in self._rules("editable"):
                rule["fields"] = [key for key in rule["fields"] if key != field["key"]]
        for change in edit.fields:
            name = change.name.strip()
            field = by_name.get(name)
            if field is None:
                field = self._new_field(change)
                fields.append(field)
            by_name[name] = fields[fields.index(field)] = field = _changed(field, change)
            if change.required_at is not None:
                self._require(field["key"], [self._stage(s, known) for s in change.required_at])

    def _new_field(self, change: FieldIn) -> dict[str, Any]:
        if not change.name.strip() or change.type is None:
            raise Invalid("OUTLINE_UNKNOWN", t("outline.fieldNeedsType", field=change.name))
        key = _free("field_", {f["key"] for f in self._form["fields"]})
        return {"key": key, "label": change.name.strip(), "type": change.type}

    def _stage(self, name: str, known: Mapping[str, str]) -> dict[str, str]:
        if _is_start(name):
            return {"stage": "start"}
        nid = known.get(name.strip())
        if nid is None or nid not in self._nodes:
            raise Invalid("OUTLINE_UNKNOWN", t("outline.noStage", step=name))
        return {"stage": "node", "node": nid}

    def _require(self, key: str, stages: list[dict[str, str]]) -> None:
        for rule in self._rules("required"):
            rule["fields"] = [k for k in rule["fields"] if k != key]
        for stage in stages:
            self._rule_at("required", stage)["fields"].append(key)
            for rule in self._rules("editable"):
                if _same_stage(rule, stage) and key not in rule["fields"]:
                    rule["fields"].append(key)
        self._form["rules"] = [
            r for r in self._form["rules"] if r.get("type") != "required" or r["fields"]
        ]

    def _rule_at(self, kind: str, stage: dict[str, str]) -> dict[str, Any]:
        for rule in self._rules(kind):
            if _same_stage(rule, stage):
                return rule
        rule = {"type": kind, **stage, "fields": []}
        self._form["rules"].append(rule)
        return rule


def _blank(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "instructions": "",
        "exec_role": "",
        "admit": None,
        "exit": {"roles": [], "rule": "any"},
    }


def _changed(field: dict[str, Any], change: FieldIn) -> dict[str, Any]:
    given = {k: v for k in _FIELD_SETTINGS if (v := getattr(change, k)) is not None}
    label = (change.new_name or "").strip() or field["label"]
    spec = FieldSpec.of({**field, **given, "label": label})
    return cast("dict[str, Any]", replace(spec, default=_as_stored(spec)).json())


def _as_stored(spec: FieldSpec) -> Any:
    try:
        return spec.parse(spec.default, {})
    except ValueError:
        return spec.default


def _same_stage(rule: Mapping[str, Any], stage: Mapping[str, str]) -> bool:
    return (rule.get("stage"), rule.get("node")) == (stage["stage"], stage.get("node"))


def _flow(places: list[tuple[str, str | None]]) -> list[dict[str, Any]]:
    flow: list[dict[str, Any]] = []
    for group, members in groupby(places, key=lambda place: _group(place[1])):
        if group is None:
            flow.extend({"type": "node", "id": nid} for nid, _ in members)
            continue
        tracks: dict[str, list[str]] = {}
        for nid, track in members:
            tracks.setdefault((track or "").strip(), []).append(nid)
        flow.append({"type": "parallel", "tracks": [{"nodes": ids} for ids in tracks.values()]})
    return flow


def _group(track: str | None) -> str | None:
    if not (track or "").strip():
        return None
    numbered = _TRACK.match((track or "").strip())
    return numbered[1] if numbered else ""
