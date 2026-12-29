from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, ClassVar, Literal, NotRequired, Protocol, TypedDict, cast, get_args

from atlas_base import LOCALES, localize, said

from ..i18n import t

__all__ = [
    "FIELD_TYPES",
    "START",
    "AtNode",
    "AtStart",
    "FieldOut",
    "FieldSpec",
    "FormDef",
    "FormEvent",
    "FormSpec",
    "Issue",
    "RuleOut",
    "RuleTypes",
    "Stage",
    "StageOut",
    "Violation",
    "empty",
    "new_form",
    "normalize",
    "rule_json",
]

type FieldType = Literal[
    "text",
    "textarea",
    "number",
    "date",
    "select",
    "multiselect",
    "boolean",
    "member",
    "url",
    "file",
]
FIELD_TYPES: tuple[str, ...] = get_args(FieldType.__value__)
TYPE_PROPS: dict[str, dict[str, Any]] = {
    "text": {"max_length": 100},
    "textarea": {"max_length": 2000},
    "number": {"unit": "", "min": None, "max": None, "precision": 0},
    "select": {"options": []},
    "multiselect": {"options": []},
    "member": {"multiple": False},
    "file": {"multiple": False},
}
KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
LABEL_MAX = 32
FIELDS_MAX = 100
YES, NO = t("form.yes"), t("form.no")


type IssueLevel = Literal["error", "warn"]


class Issue(TypedDict):
    """发布校验查出的一个问题。"""

    level: IssueLevel
    message: str
    node: str | None
    field: str | None
    form_field: NotRequired[str | None]


class FieldOut(TypedDict):
    """一个字段：只写这个类型有的设置（TYPE_PROPS）。"""

    key: str
    label: str
    type: FieldType
    help: NotRequired[str]
    default: NotRequired[Any]
    max_length: NotRequired[int]
    unit: NotRequired[str]
    min: NotRequired[float | None]
    max: NotRequired[float | None]
    precision: NotRequired[int]
    options: NotRequired[list[str]]
    multiple: NotRequired[bool]


class AtStart(TypedDict):
    stage: Literal["start"]


class AtNode(TypedDict):
    stage: Literal["node"]
    node: str


type StageOut = AtStart | AtNode


class RuleBody(TypedDict):
    type: str
    fields: list[str]


class StartRuleOut(AtStart, RuleBody):
    pass


class NodeRuleOut(AtNode, RuleBody):
    pass


type RuleOut = StartRuleOut | NodeRuleOut


class FormDef(TypedDict):
    """表单定义：字段 + 规则。"""

    fields: list[FieldOut]
    rules: list[RuleOut]


def empty(v: Any) -> bool:
    return v is None or v == "" or (isinstance(v, list) and not v)


def new_form() -> dict[str, Any]:
    return {"fields": [], "rules": []}


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    type: str
    help: str = ""
    default: Any = None
    max_length: int = 0
    unit: str = ""
    min: float | None = None
    max: float | None = None
    precision: int = 0
    options: tuple[str, ...] = ()
    multiple: bool = False

    @classmethod
    def of(cls, raw: Mapping[str, Any]) -> FieldSpec:
        kind = str(raw.get("type") or "")
        props: dict[str, Any] = {}
        for prop, default in TYPE_PROPS.get(kind, {}).items():
            v = raw.get(prop, default)
            number = isinstance(v, int | float) and not isinstance(v, bool)
            if prop == "options":
                v = tuple(str(o).strip() for o in v) if isinstance(v, list) else ()
            elif prop == "multiple":
                v = bool(v)
            elif prop == "unit":
                v = str(v or "").strip()
            elif prop in ("max_length", "precision"):
                v = int(v) if number else default
            elif prop in ("min", "max"):
                v = v if number else None
            props[prop] = v
        return cls(
            key=str(raw.get("key") or "").strip(),
            label=str(raw.get("label") or "").strip(),
            type=kind,
            help=str(raw.get("help") or "").strip(),
            default=None if empty(raw.get("default")) else raw["default"],
            **props,
        )

    def json(self) -> FieldOut:
        out: dict[str, Any] = {"key": self.key, "label": self.label, "type": self.type}
        if self.help:
            out["help"] = self.help
        for prop in TYPE_PROPS.get(self.type, {}):
            v = getattr(self, prop)
            out[prop] = list(v) if prop == "options" else v
        if not empty(self.default):
            out["default"] = self.default
        return cast("FieldOut", out)

    def validate(self, nm: str) -> list[Issue]:
        key = self.key
        out: list[Issue] = []
        if self.type in ("select", "multiselect"):
            opts = self.options
            if not opts:
                out.append(_issue("error", t("form.noOptions", field=nm), key))
            elif any(not o for o in opts):
                out.append(_issue("error", t("form.blankOption", field=nm), key))
            elif len(set(opts)) != len(opts):
                out.append(_issue("error", t("form.optionsRepeated", field=nm), key))
        if self.type == "number":
            lo, hi = self.min, self.max
            if lo is not None and hi is not None and lo > hi:
                out.append(_issue("error", t("form.minOverMax", field=nm), key))
        if self.type in ("text", "textarea") and int(self.max_length or 0) <= 0:
            out.append(_issue("error", t("form.lengthNotPositive", field=nm), key))
        if not empty(self.default):
            if self.type in ("member", "file", "multiselect"):
                out.append(_issue("error", t("form.noDefault", field=nm), key))
            else:
                msg = self.check(self.default)
                if msg:
                    out.append(_issue("error", t("form.badDefault", field=nm, problem=msg), key))
        return out

    def parse(self, raw: Any, people: Mapping[str, str]) -> Any:
        if empty(raw):
            return None
        kind = self.type
        multiple = kind == "multiselect" or (kind in ("member", "file") and self.multiple)
        if multiple:
            items = raw if isinstance(raw, list) else [raw]
            vals = [self._parse_one(x, people) for x in items if not empty(x)]
            return list(dict.fromkeys(vals)) or None
        if isinstance(raw, list):
            raise ValueError(t("form.onlyOne"))
        return self._parse_one(raw, people)

    def _parse_one(self, raw: Any, people: Mapping[str, str]) -> Any:
        kind = self.type
        if kind == "number":
            if isinstance(raw, bool):
                raise ValueError(t("form.mustBeNumber"))
            if isinstance(raw, int | float):
                return raw
            try:
                n = float(str(raw).strip())
            except ValueError:
                raise ValueError(t("form.mustBeNumber")) from None
            return int(n) if n.is_integer() else n
        if kind == "boolean":
            if isinstance(raw, bool):
                return raw
            s = str(raw).strip()
            for answer, words in ((True, YES), (False, NO)):
                if s.casefold() in {localize(words, code).casefold() for code in LOCALES}:
                    return answer
            raise ValueError(t("form.mustBeYesNo"))
        if kind == "member":
            uid = people.get(str(raw).strip().lower())
            if uid is None:
                raise ValueError(t("form.notMember", raw=raw))
            return uid
        if kind == "file":
            p = str(raw).replace("\\", "/").strip().strip("/")
            if not p or any(not s or s.startswith(".") for s in p.split("/")):
                raise ValueError(t("form.mustBePath"))
            return p
        if not isinstance(raw, str | int | float) or isinstance(raw, bool):
            raise ValueError(t("form.mustBeText"))
        return str(raw).strip() or None

    def check(self, v: Any) -> str:
        if empty(v):
            return ""
        kind = self.type
        if kind in ("text", "textarea", "url"):
            if not isinstance(v, str):
                return t("form.mustBeText")
            if kind != "url" and len(v) > int(self.max_length or 0):
                return t("form.tooLong", count=self.max_length)
            if kind == "url" and not re.match(r"^https?://[^\s/]+", v):
                return t("form.mustBeLink")
        if kind == "number":
            if not isinstance(v, int | float) or isinstance(v, bool):
                return t("form.mustBeNumber")
            if self.min is not None and v < self.min:
                return t("form.tooSmall", least=self.min)
            if self.max is not None and v > self.max:
                return t("form.tooBig", most=self.max)
            p = int(self.precision or 0)
            if abs(round(v * 10**p) - v * 10**p) > 1e-9:
                return t("form.tooPrecise", count=p) if p else t("form.mustBeWhole")
        if kind == "date":
            try:
                date.fromisoformat(str(v))
            except ValueError:
                return t("form.mustBeDate")
        if kind == "select" and v not in (self.options or []):
            return t("form.mustBeOption", options=list(self.options))
        if kind == "multiselect" and (
            not isinstance(v, list) or any(x not in (self.options or []) for x in v)
        ):
            return t("form.mustBeOption", options=list(self.options))
        if kind == "boolean" and not isinstance(v, bool):
            return t("form.mustBeYesNo")
        return ""


@dataclass(frozen=True)
class Stage:
    kind: Literal["start", "node"]
    node: str | None = None

    @classmethod
    def at(cls, node_id: str) -> Stage:
        return cls("node", node_id)

    @classmethod
    def parse(cls, raw: Mapping[str, Any]) -> Stage | None:
        if raw.get("stage") == "start":
            return START
        node = raw.get("node")
        if raw.get("stage") == "node" and isinstance(node, str) and node:
            return cls("node", node)
        return None

    def json(self) -> StageOut:
        if self.kind == "start":
            return {"stage": "start"}
        return {"stage": "node", "node": self.node or ""}

    def name(self, node_names: Mapping[str, str]) -> str:
        if self.kind == "start":
            return t("stage.start")
        return node_names.get(self.node or "", self.node or "")


START = Stage("start")

Progress = Literal["pending", "active", "submitted"]


@dataclass(frozen=True)
class FormEvent:
    kind: Literal["start", "submit", "edit"]
    stage: Stage | None
    before: Mapping[str, Any]
    after: Mapping[str, Any]
    progress: Mapping[Stage, Progress]
    node_names: Mapping[str, str]

    def changed(self) -> list[str]:
        keys = dict.fromkeys([*self.before, *self.after])
        return [k for k in keys if _norm(self.before.get(k)) != _norm(self.after.get(k))]


def _norm(v: Any) -> Any:
    return None if empty(v) else v


@dataclass(frozen=True)
class Violation:
    field: str
    rule: str
    message: str

    def json(self) -> dict[str, str]:
        return {"field": self.field, "rule": self.rule, "message": self.message}


def rule_json(rule: RequiredRule | EditableRule) -> RuleOut:
    fields = list(rule.fields)
    if rule.stage.kind == "start":
        return {"stage": "start", "type": rule.type, "fields": fields}
    return {"stage": "node", "node": rule.stage.node or "", "type": rule.type, "fields": fields}


class FormRule(Protocol):
    type: ClassVar[str]
    stage: Stage
    fields: tuple[str, ...]

    def validate(self, form: FormSpec, node_ids: Iterable[str]) -> list[Issue]: ...

    def check(self, form: FormSpec, event: FormEvent) -> list[Violation]: ...


@dataclass(frozen=True)
class RequiredRule:
    type: ClassVar[str] = "required"
    stage: Stage
    fields: tuple[str, ...]

    def validate(self, form: FormSpec, node_ids: Iterable[str]) -> list[Issue]:
        out: list[Issue] = []
        for key in self.fields:
            f = form.field(key)
            if f is not None and self.stage.kind == "start" and f.type == "file":
                out.append(
                    _issue(
                        "error",
                        t(
                            "form.fileAtStart",
                            field=f.label,
                        ),
                        key,
                    )
                )
        return out

    def check(self, form: FormSpec, event: FormEvent) -> list[Violation]:
        out: list[Violation] = []
        where = self.stage.name(event.node_names)
        if event.kind in ("start", "submit") and event.stage == self.stage:
            for key in self.fields:
                f = form.field(key)
                if f is not None and empty(event.after.get(key)):
                    out.append(
                        Violation(
                            f.label,
                            self.type,
                            t("form.neededAtStart", field=f.label)
                            if self.stage.kind == "start"
                            else t("form.neededBeforeSubmit", field=f.label),
                        )
                    )
        if event.kind == "edit" and event.progress.get(self.stage) == "submitted":
            for key in self.fields:
                f = form.field(key)
                if f is None:
                    continue
                if not empty(event.before.get(key)) and empty(event.after.get(key)):
                    out.append(
                        Violation(
                            f.label,
                            self.type,
                            t(
                                "form.cantClear",
                                node=where,
                                field=f.label,
                            ),
                        )
                    )
        return out


@dataclass(frozen=True)
class EditableRule:
    type: ClassVar[str] = "editable"
    stage: Stage
    fields: tuple[str, ...]

    def validate(self, form: FormSpec, node_ids: Iterable[str]) -> list[Issue]:
        out: list[Issue] = []
        for rule in form.rules:
            if rule.type != "required" or rule.stage != self.stage:
                continue
            for key in rule.fields:
                f = form.field(key)
                if f is not None and key not in self.fields:
                    out.append(
                        _issue(
                            "warn",
                            t(
                                "form.requiredNotEditable",
                                node=_stage_label(self.stage),
                                field=f.label,
                            ),
                            key,
                        )
                    )
        return out

    def check(self, form: FormSpec, event: FormEvent) -> list[Violation]:
        if event.kind not in ("start", "edit") or event.stage != self.stage:
            return []
        out: list[Violation] = []
        where = self.stage.name(event.node_names)
        for key in event.changed():
            f = form.field(key)
            if f is not None and key not in self.fields:
                said = (
                    t("form.notAtStart", field=f.label)
                    if self.stage.kind == "start"
                    else t("form.notInStep", node=where, field=f.label)
                )
                out.append(Violation(f.label, self.type, said))
        return out


class RuleTypes:
    known: ClassVar[dict[str, type[RequiredRule] | type[EditableRule]]] = {
        RequiredRule.type: RequiredRule,
        EditableRule.type: EditableRule,
    }

    @classmethod
    def parse(cls, raw: Mapping[str, Any]) -> RequiredRule | EditableRule | None:
        rule = cls.known.get(str(raw.get("type") or ""))
        stage = Stage.parse(raw)
        if rule is None or stage is None:
            return None
        return rule(stage, tuple(str(k) for k in raw.get("fields") or []))


def _stage_label(stage: Stage) -> str:
    return t("stage.start") if stage.kind == "start" else str(stage.node)


def _issue(level: IssueLevel, message: str, form_field: str | None = None) -> Issue:
    return {
        "level": level,
        "message": message,
        "node": None,
        "field": "form",
        "form_field": form_field,
    }


def normalize(raw: Any, node_ids: Iterable[str]) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return new_form()
    fields = [FieldSpec.of(f) for f in raw.get("fields") or [] if isinstance(f, Mapping)]
    keys = {f.key for f in fields}
    nodes = set(node_ids)
    rules: list[dict[str, Any]] = []
    for r in raw.get("rules") or []:
        if not isinstance(r, Mapping):
            continue
        stage = Stage.parse(r)
        if stage is not None and stage.kind == "node" and stage.node not in nodes:
            continue
        rule = {"type": str(r.get("type") or ""), **(stage.json() if stage else {"stage": None})}
        rule["fields"] = list(
            dict.fromkeys(str(k) for k in r.get("fields") or [] if str(k) in keys)
        )
        rules.append(rule)
    return {"fields": [f.json() for f in fields], "rules": rules}


class FormSpec:
    def __init__(self, raw: Mapping[str, Any] | None) -> None:
        raw = raw or {}
        self.fields = [FieldSpec.of(f) for f in raw.get("fields") or []]
        self._by_key = {f.key: f for f in self.fields}
        self._by_label = {f.label: f for f in self.fields}
        self._raw_rules = [dict(r) for r in raw.get("rules") or []]
        self.rules = [rule for r in self._raw_rules if (rule := RuleTypes.parse(r))]

    def field(self, key: str) -> FieldSpec | None:
        return self._by_key.get(key)

    def by_label(self, label: str) -> FieldSpec | None:
        return self._by_label.get(label)

    def _rule(self, type_: str, stage: Stage) -> RequiredRule | EditableRule | None:
        return next((r for r in self.rules if r.type == type_ and r.stage == stage), None)

    def required_at(self, stage: Stage) -> list[FieldSpec]:
        r = self._rule("required", stage)
        return [f for f in self.fields if r and f.key in r.fields]

    def editable_at(self, stage: Stage) -> list[FieldSpec] | None:
        r = self._rule("editable", stage)
        return None if r is None else [f for f in self.fields if f.key in r.fields]

    def defaults(self) -> dict[str, Any]:
        return {f.key: f.default for f in self.fields if not empty(f.default)}

    def validate(self, node_ids: Iterable[str]) -> tuple[list[Issue], list[Issue]]:
        nodes = list(node_ids)
        issues: list[Issue] = []
        if len(self.fields) > FIELDS_MAX:
            issues.append(_issue("error", t("form.tooManyFields", count=FIELDS_MAX)))
        labels: set[str] = set()
        keys: set[str] = set()
        for i, f in enumerate(self.fields):
            key, label = f.key, f.label
            nm = t("form.quoted", name=label) if label else t("form.nthField", nth=i + 1)
            if not label:
                issues.append(_issue("error", t("form.fieldNoName", nth=i + 1), key or None))
            elif len(label) > LABEL_MAX:
                issues.append(
                    _issue("error", t("form.fieldNameTooLong", field=nm, count=LABEL_MAX), key)
                )
            elif label in labels:
                issues.append(_issue("error", t("form.fieldRepeated", field=nm), key))
            labels.add(label)
            if not key:
                issues.append(_issue("error", t("form.fieldNoKey", field=nm)))
            elif not KEY_PATTERN.match(key):
                issues.append(
                    _issue(
                        "error",
                        t("form.badKey", field=nm),
                        key,
                    )
                )
            elif key in keys:
                issues.append(_issue("error", t("form.keyRepeated", key=key), key))
            keys.add(key)
            if f.type not in FIELD_TYPES:
                issues.append(
                    _issue(
                        "error",
                        t(
                            "form.badType",
                            field=nm,
                            type=f.type,
                            types=list(FIELD_TYPES),
                        ),
                        key,
                    )
                )
                continue
            issues.extend(f.validate(nm))
        seen: set[tuple[str, Stage]] = set()
        for i, r in enumerate(self._raw_rules):
            n = t("form.nthRule", nth=i + 1)
            if r.get("type") not in RuleTypes.known:
                issues.append(
                    _issue(
                        "error",
                        t(
                            "form.badRuleType",
                            rule=n,
                            type=r.get("type"),
                            types=list(RuleTypes.known),
                        ),
                    )
                )
                continue
            stage = Stage.parse(r)
            if stage is None or (stage.kind == "node" and stage.node not in nodes):
                issues.append(_issue("error", t("form.badStage", rule=n)))
                continue
            if (r["type"], stage) in seen:
                issues.append(_issue("error", t("form.ruleRepeated", rule=n)))
            seen.add((r["type"], stage))
            missing = [k for k in r.get("fields") or [] if k not in self._by_key]
            if missing:
                issues.append(_issue("error", t("form.ruleNoField", rule=n, fields=missing)))
            if not r.get("fields"):
                issues.append(_issue("warn", t("form.ruleEmpty", rule=n)))
        for rule in self.rules:
            issues.extend(rule.validate(self, nodes))
        if not self.fields:
            issues.append(_issue("warn", t("form.noFields")))
        return (
            [x for x in issues if x["level"] == "error"],
            [x for x in issues if x["level"] == "warn"],
        )

    def resolve(
        self, changes: Mapping[str, Any], *, people: Mapping[str, str]
    ) -> tuple[dict[str, Any], list[Violation]]:
        out: dict[str, Any] = {}
        bad: list[Violation] = []
        for label, raw in changes.items():
            f = self.by_label(str(label))
            if f is None:
                bad.append(Violation(str(label), "field", t("form.fieldMissing", field=label)))
                continue
            try:
                out[f.key] = f.parse(raw, people)
            except ValueError as exc:
                bad.append(Violation(f.label, "value", _wrong(f, said(exc))))
        return out, bad

    def check(self, event: FormEvent) -> list[Violation]:
        out: list[Violation] = []
        for key in event.changed():
            f = self.field(key)
            if f is None:
                continue
            msg = f.check(event.after.get(key))
            if msg:
                out.append(Violation(f.label, "value", _wrong(f, msg)))
        for rule in self.rules:
            out.extend(rule.check(self, event))
        return out

    def text(self, f: FieldSpec, v: Any, names: Mapping[str, str]) -> str:
        if empty(v):
            return t("form.blank")
        items = v if isinstance(v, list) else [v]
        match f.type:
            case "member":
                return t("form.items", items=[names.get(str(x), str(x)) for x in items])
            case "boolean":
                return YES if v else NO
            case "number":
                return f"{_num(v)}{' ' + f.unit if f.unit else ''}"
            case _:
                return t("form.items", items=[str(x) for x in items])

    def input_value(self, f: FieldSpec, v: Any, accounts: Mapping[str, str]) -> Any:
        if empty(v):
            return None
        match f.type:
            case "member":
                if isinstance(v, list):
                    return [accounts.get(str(x), str(x)) for x in v]
                return accounts.get(str(v), str(v))
            case "boolean":
                return YES if v else NO
            case _:
                return v


def _wrong(f: FieldSpec, problem: str) -> str:
    return t("form.wrong", field=f.label, problem=problem)


def _num(v: Any) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
