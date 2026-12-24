"""流程表单的值（FormValues）：存在流程行上，按发起时锁定版本的表单定义解释。

★ 必填、可改都是表单规则（structure/form.py）：这里只组装「在做什么、在哪个阶段、各阶段走到哪」
  的表单事件交给规则查，有一条违规整次都不改。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, TypedDict

from ..errors import Invalid
from ..structure.form import (
    START,
    AtNode,
    AtStart,
    FieldOut,
    FieldSpec,
    FormEvent,
    FormSpec,
    Progress,
    RuleOut,
    Stage,
    Violation,
    empty,
    rule_json,
)
from .models import ProcessNode
from .status import NodeStatus

__all__ = ["FormValues", "FormView", "People", "raise_violations"]

#: 节点状态 → 表单规则里的阶段进度：交过 = 准出评审中、待下游准入、已通过
_PROGRESS: dict[str, Progress] = {
    NodeStatus.WORKING: "active",
    NodeStatus.EXIT_REVIEW: "submitted",
    NodeStatus.EXITED: "submitted",
    NodeStatus.PASSED: "submitted",
}


@dataclass
class People:
    """团队里能选的人：成员字段按账号换用户 id，记录和开工指令里按用户 id 写名字。"""

    by_account: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    accounts: dict[str, str] = field(default_factory=dict)


class FormFieldOut(FieldOut):
    #: 存的值
    value: Any
    #: 改的时候的写法（成员写账号、是否写「是 / 否」）
    input: Any
    #: 给人看的
    text: str | None


class StageFields(TypedDict):
    """这个阶段要填和能改的字段（标识）；editable 为空 = 不限。"""

    required: list[str]
    editable: list[str] | None


class StartFormStage(AtStart, StageFields):
    pass


class NodeFormStage(AtNode, StageFields):
    pass


type FormStageOut = StartFormStage | NodeFormStage


class FormOut(TypedDict):
    fields: list[FormFieldOut]
    rules: list[RuleOut]
    #: 进行中的节点还没填的必填字段：{节点: [字段标识]}
    missing: dict[str, list[str]]
    #: 交过的必填字段，能改不能清空：{字段标识: 哪个阶段交过}
    locked: dict[str, str]
    #: 带了阶段才有
    stage: FormStageOut | None


@dataclass
class FormView:
    """读表单、改表单的返回：定义、值（存的、接口写法、给人看的）、进行中的节点还缺什么、
    哪些字段交过不能清空；带了阶段就再给这个阶段要填和能改的字段。"""

    spec: FormSpec
    values: dict[str, Any]
    people: People
    missing: dict[str, list[str]]
    locked: dict[str, str]
    stage: Stage | None = None

    def json(self) -> FormOut:
        def one(f: FieldSpec) -> FormFieldOut:
            v = self.values.get(f.key)
            return {
                **f.json(),
                "value": v,
                "input": self.spec.input_value(f, v, self.people.accounts),
                "text": None if empty(v) else self.spec.text(f, v, self.people.names),
            }

        return {
            "fields": [one(f) for f in self.spec.fields],
            "rules": [rule_json(r) for r in self.spec.rules],
            "missing": self.missing,
            "locked": self.locked,
            "stage": self._at(self.stage) if self.stage is not None else None,
        }

    def _at(self, stage: Stage) -> FormStageOut:
        editable = self.spec.editable_at(stage)
        fields: StageFields = {
            "required": [f.key for f in self.spec.required_at(stage)],
            "editable": None if editable is None else [f.key for f in editable],
        }
        if stage.kind == "start":
            return {"stage": "start", **fields}
        return {"stage": "node", "node": stage.node or "", **fields}


def raise_violations(bad: list[Violation]) -> None:
    if bad:
        raise Invalid(
            "FORM_INVALID",
            "；".join(v.message for v in bad[:5]) + ("…" if len(bad) > 5 else ""),
            violations=[v.json() for v in bad],
        )


class FormValues:
    """一条流程的表单值：{字段标识: 存的值}，和解释它的定义。"""

    def __init__(self, structure: dict[str, Any], values: Mapping[str, Any] | None = None) -> None:
        self.spec = FormSpec(structure.get("form"))
        self.values = dict(values or {})
        self._names = {
            nid: spec.get("name") or nid for nid, spec in (structure.get("nodes") or {}).items()
        }

    @property
    def needs_people(self) -> bool:
        """有成员字段：写出来要用到人的名字。"""
        return any(f.type == "member" for f in self.spec.fields)

    # ───────────────────────────── 发起、修改、提交

    @classmethod
    def at_start(
        cls, structure: dict[str, Any], raw: Mapping[str, Any], people: People
    ) -> FormValues:
        """发起时的表单：按名称换算 → 默认值（发起阶段能填的）→ 按发起事件查规则。"""
        form = cls(structure)
        spec = form.spec
        values, bad = spec.resolve(raw, people=people.by_account)
        bad += [
            Violation(f.label, "value", f"「{f.label}」发起后才能选：那时流程空间还是空的")
            for f in spec.fields
            if f.type == "file" and not empty(values.get(f.key))
        ]
        editable = spec.editable_at(START)
        allowed = None if editable is None else {f.key for f in editable}
        after = {
            **{k: v for k, v in spec.defaults().items() if allowed is None or k in allowed},
            **values,
        }
        event = FormEvent("start", START, {}, after, {START: "active"}, {})
        raise_violations(bad + spec.check(event))
        form.values = _filled(after)
        return form

    def files_in(self, changes: Mapping[str, Any]) -> list[str]:
        """这些修改里文件字段选的路径。"""
        return [
            p
            for k, v in changes.items()
            if (f := self.spec.field(k)) and f.type == "file" and not empty(v)
            for p in (v if isinstance(v, list) else [v])
        ]

    def apply(
        self,
        changes: Mapping[str, Any],
        *,
        stage: Stage | None,
        nodes: Mapping[str, ProcessNode],
        names: Mapping[str, str],
    ) -> list[dict[str, Any]]:
        """按字段合并（changes 按标识，已换算过），返回改了什么（改前改后）；违规整次不改。"""
        before, after = self.values, {**self.values, **changes}
        self._check("edit", stage, before, after, nodes)
        diff = []
        for key in changes:
            f = self.spec.field(key)
            if f is None or _same(before.get(key), after.get(key)):
                continue
            diff.append(
                {
                    "key": key,
                    "label": f.label,
                    "before": self.spec.text(f, before.get(key), names),
                    "after": self.spec.text(f, after.get(key), names),
                }
            )
        if diff:
            self.values = _filled(after)
        return diff

    def check_submit(self, stage: Stage, nodes: Mapping[str, ProcessNode]) -> None:
        """这个阶段提交评审：必填的都填了没有。"""
        self._check("submit", stage, self.values, self.values, nodes)

    def _check(
        self,
        kind: Any,
        stage: Stage | None,
        before: Mapping[str, Any],
        after: Mapping[str, Any],
        nodes: Mapping[str, ProcessNode],
    ) -> None:
        event = FormEvent(kind, stage, before, after, _progress(nodes), self._names)
        raise_violations(self.spec.check(event))

    # ───────────────────────────── 读

    def filled(self, names: Mapping[str, str]) -> list[tuple[str, str]]:
        """填了的字段：[(名称, 给人看的值)]。"""
        return [
            (f.label, self.spec.text(f, self.values[f.key], names))
            for f in self.spec.fields
            if not empty(self.values.get(f.key))
        ]

    def missing_at(self, stage: Stage) -> list[FieldSpec]:
        """这个阶段提交前还要填的字段。"""
        return [f for f in self.spec.required_at(stage) if empty(self.values.get(f.key))]

    def view(
        self, nodes: Mapping[str, ProcessNode], people: People, stage: Stage | None
    ) -> FormView:
        progress = _progress(nodes)
        missing = {
            nid: [f.key for f in self.missing_at(Stage.at(nid))]
            for nid, n in nodes.items()
            if n.status == NodeStatus.WORKING
        }
        locked: dict[str, str] = {}
        for rule in self.spec.rules:
            if rule.type == "required" and progress.get(rule.stage) == "submitted":
                for key in rule.fields:
                    locked.setdefault(key, rule.stage.name(self._names))
        return FormView(
            self.spec,
            dict(self.values),
            people,
            {k: v for k, v in missing.items() if v},
            locked,
            stage,
        )


def _progress(nodes: Mapping[str, ProcessNode]) -> dict[Stage, Progress]:
    out: dict[Stage, Progress] = {START: "submitted"}
    for nid, n in nodes.items():
        out[Stage.at(nid)] = _PROGRESS.get(n.status, "pending")
    return out


def _filled(values: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in values.items() if not empty(v)}


def _same(a: Any, b: Any) -> bool:
    return (None if empty(a) else a) == (None if empty(b) else b)
