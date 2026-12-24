"""流程表单（共享内核，c4-model/teamflow/code-form.html）：表单定义 = 字段 + 规则。

模板结构里的 form（模板草稿、模板版本、市场版本里存的都是它）：

    {
      "fields": [                                     # 字段：顺序即表单顺序；只管取值合不合格
        {"key": "priority", "label": "优先级", "type": "select",
         "options": ["P0 紧急", "P1 高"], "default": "P1 高"},
        {"key": "estimate", "label": "预估工时", "type": "number", "unit": "人天", "precision": 1}
      ],
      "rules": [                                      # 规则：按阶段（发起 + 每个节点）写
        {"type": "required", "stage": "start", "fields": ["priority"]},
        {"type": "editable", "stage": "node", "node": "n2", "fields": ["estimate"]}
      ]
    }

★ 字段的标识（key）和名称（label）都在表单内唯一；值按标识存。接口和数字员工的 MCP 工具按名称传、
  值用给人看的写法（选项写文字、是否写「是 / 否」、成员写账号），resolve 换算成存的值。
★ 规则按 type 扩展：一种类型一个类，登记在 RuleTypes。不认识的 type 发布时报错，不悄悄忽略。
★ 这里只有纯函数：规则要的运行时状态（在做什么、在哪个阶段、各阶段走到哪）由流程运行组装成
  FormEvent 传进来。人和数字员工按同一套规则查，这里没有「数字员工」的概念。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, ClassVar, Literal, NotRequired, Protocol, TypedDict, cast, get_args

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

#: 十种字段类型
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
#: 类型专有设置和它们的缺省值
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
YES, NO = "是", "否"


type IssueLevel = Literal["error", "warn"]


class Issue(TypedDict):
    """发布校验查出的一个问题。"""

    #: error 挡发布；warn 只提示
    level: IssueLevel
    message: str
    node: str | None
    #: 结构里哪一项；表单的问题是 "form"，form_field 是字段标识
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
    """发起这个阶段。"""

    stage: Literal["start"]


class AtNode(TypedDict):
    """某个节点这个阶段。"""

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


#: 一条规则：在哪个阶段、什么规则、管哪些字段
type RuleOut = StartRuleOut | NodeRuleOut


class FormDef(TypedDict):
    """表单定义：字段 + 规则。"""

    fields: list[FieldOut]
    rules: list[RuleOut]


def empty(v: Any) -> bool:
    return v is None or v == "" or (isinstance(v, list) and not v)


def new_form() -> dict[str, Any]:
    return {"fields": [], "rules": []}


# ───────────────────────────── 字段


@dataclass(frozen=True)
class FieldSpec:
    """一个字段：只管「这个值合不合格」，不管什么时候必须有、什么时候能改（那是规则）。"""

    #: 值按它存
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
    #: 只存文字
    options: tuple[str, ...] = ()
    multiple: bool = False

    @classmethod
    def of(cls, raw: Mapping[str, Any]) -> FieldSpec:
        """只留认识的属性；类型不认识的原样留着，由发布校验报错。"""
        t = str(raw.get("type") or "")
        props: dict[str, Any] = {}
        for prop, default in TYPE_PROPS.get(t, {}).items():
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
            type=t,
            help=str(raw.get("help") or "").strip(),
            default=None if empty(raw.get("default")) else raw["default"],
            **props,
        )

    def json(self) -> FieldOut:
        """存库、给接口的形状：只写这个类型有的设置。"""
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
                out.append(_issue("error", f"{nm}还没有选项", key))
            elif any(not o for o in opts):
                out.append(_issue("error", f"{nm}有空选项", key))
            elif len(set(opts)) != len(opts):
                out.append(_issue("error", f"{nm}的选项重复", key))
        if self.type == "number":
            lo, hi = self.min, self.max
            if lo is not None and hi is not None and lo > hi:
                out.append(_issue("error", f"{nm}的最小值大于最大值", key))
        if self.type in ("text", "textarea") and int(self.max_length or 0) <= 0:
            out.append(_issue("error", f"{nm}的最多字数要大于 0", key))
        if not empty(self.default):
            if self.type in ("member", "file", "multiselect"):
                out.append(_issue("error", f"{nm}不能设默认值", key))
            else:
                msg = self.check(self.default)
                if msg:
                    out.append(_issue("error", f"{nm}的默认值{msg}", key))
        return out

    def parse(self, raw: Any, people: Mapping[str, str]) -> Any:
        """给人看的写法 → 存的值；换不过来抛 ValueError（说明原因）。"""
        if empty(raw):
            return None
        t = self.type
        multiple = t == "multiselect" or (t in ("member", "file") and self.multiple)
        if multiple:
            items = raw if isinstance(raw, list) else [raw]
            vals = [self._parse_one(x, people) for x in items if not empty(x)]
            return list(dict.fromkeys(vals)) or None
        if isinstance(raw, list):
            raise ValueError("只能填一个")
        return self._parse_one(raw, people)

    def _parse_one(self, raw: Any, people: Mapping[str, str]) -> Any:
        t = self.type
        if t == "number":
            if isinstance(raw, bool):
                raise ValueError("要填数字")
            if isinstance(raw, int | float):
                return raw
            try:
                n = float(str(raw).strip())
            except ValueError:
                raise ValueError("要填数字") from None
            return int(n) if n.is_integer() else n
        if t == "boolean":
            if isinstance(raw, bool):
                return raw
            s = str(raw).strip()
            if s in (YES, NO):
                return s == YES
            raise ValueError("要填「是」或「否」")
        if t == "member":
            uid = people.get(str(raw).strip().lower())
            if uid is None:
                raise ValueError(f"选不了「{raw}」：只能选这个团队的成员（写账号）")
            return uid
        if t == "file":
            p = str(raw).replace("\\", "/").strip().strip("/")
            if not p or any(not s or s.startswith(".") for s in p.split("/")):
                raise ValueError("要写流程空间里的文件路径，例如「技术方案/方案.md」")
            return p
        if not isinstance(raw, str | int | float) or isinstance(raw, bool):
            raise ValueError("要填文字")
        return str(raw).strip() or None

    def check(self, v: Any) -> str:
        """存的值合不合格；合格返回空串。"""
        if empty(v):
            return ""
        t = self.type
        if t in ("text", "textarea", "url"):
            if not isinstance(v, str):
                return "要填文字"
            if t != "url" and len(v) > int(self.max_length or 0):
                return f"最多 {self.max_length} 个字"
            if t == "url" and not re.match(r"^https?://[^\s/]+", v):
                return "要填完整的链接，例如 https://…"
        if t == "number":
            if not isinstance(v, int | float) or isinstance(v, bool):
                return "要填数字"
            if self.min is not None and v < self.min:
                return f"不能小于 {self.min}"
            if self.max is not None and v > self.max:
                return f"不能大于 {self.max}"
            p = int(self.precision or 0)
            if abs(round(v * 10**p) - v * 10**p) > 1e-9:
                return f"最多 {p} 位小数" if p else "只能填整数"
        if t == "date":
            try:
                date.fromisoformat(str(v))
            except ValueError:
                return "要填日期，例如 2027-01-15"
        if t == "select" and v not in (self.options or []):
            return f"只能从选项里选：{'、'.join(self.options or [])}"
        if t == "multiselect" and (
            not isinstance(v, list) or any(x not in (self.options or []) for x in v)
        ):
            return f"只能从选项里选：{'、'.join(self.options or [])}"
        if t == "boolean" and not isinstance(v, bool):
            return "要填「是」或「否」"
        return ""


# ───────────────────────────── 阶段、事件、违规


@dataclass(frozen=True)
class Stage:
    """阶段：发起，或者某个节点。

    JSON 里写 {"stage": "start"} 或 {"stage": "node", "node": "n2"}：发起不混进节点 id。
    """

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
            return "发起"
        return node_names.get(self.node or "", self.node or "")


START = Stage("start")

#: 各阶段走到哪：还没到 / 进行中 / 交过（发起后；节点准出评审中、待下游准入、已通过）
Progress = Literal["pending", "active", "submitted"]


@dataclass(frozen=True)
class FormEvent:
    """规则查的时候要的上下文，由流程运行组装。

    kind     start 发起；submit 某个节点提交评审；edit 改表单
    stage    在哪个阶段：发起时是 START；提交时是那个节点；改表单时是数字员工所在的节点或
             人所在的步骤页，流程概览上改为 None（不属于某个阶段）
    before   改之前的值（按标识，存的值）
    after    改之后的值
    progress 各阶段走到哪
    """

    kind: Literal["start", "submit", "edit"]
    stage: Stage | None
    before: Mapping[str, Any]
    after: Mapping[str, Any]
    progress: Mapping[Stage, Progress]
    #: 阶段的显示名（节点 id → 名字），只用来写给人看的话
    node_names: Mapping[str, str]

    def changed(self) -> list[str]:
        keys = dict.fromkeys([*self.before, *self.after])
        return [k for k in keys if _norm(self.before.get(k)) != _norm(self.after.get(k))]


def _norm(v: Any) -> Any:
    return None if empty(v) else v


@dataclass(frozen=True)
class Violation:
    """一条违规，写成给人看的话：接口原样返回 422，MCP 工具结果里也是它。"""

    field: str
    rule: str
    message: str

    def json(self) -> dict[str, str]:
        return {"field": self.field, "rule": self.rule, "message": self.message}


# ───────────────────────────── 规则（按 type 扩展）


def rule_json(rule: RequiredRule | EditableRule) -> RuleOut:
    """一条规则在接口里的形状。"""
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
    """必填：发起、提交这个阶段时这些字段要有值；改表单时，阶段已经交过的不能清空（能改）。
    节点被驳回、打回重做时回到协同中，「不能清空」随之解除。"""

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
                        f"「{f.label}」是文件字段，不能发起时必填（那时流程空间还是空的）",
                        key,
                    )
                )
        return out

    def check(self, form: FormSpec, event: FormEvent) -> list[Violation]:
        out: list[Violation] = []
        where = self.stage.name(event.node_names)
        if event.kind in ("start", "submit") and event.stage == self.stage:
            hint = "发起时要填" if self.stage.kind == "start" else "提交评审前要填"
            for key in self.fields:
                f = form.field(key)
                if f is not None and empty(event.after.get(key)):
                    out.append(Violation(f.label, self.type, f"「{f.label}」{hint}"))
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
                            f"「{where}」已经提交过，「{f.label}」能改不能清空",
                        )
                    )
        return out


@dataclass(frozen=True)
class EditableRule:
    """可改：在这个阶段里改（发起时填、数字员工在它的节点里改、人在步骤页里改）只能改这些字段；
    事件没有阶段（流程概览上人改）不管。阶段没有这条规则 = 不限。"""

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
                            f"「{_stage_label(self.stage)}」必填「{f.label}」，"
                            "但这个阶段不能改它：只能在前面的阶段填好",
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
                verb = "发起时不能填" if self.stage.kind == "start" else f"「{where}」这一步不能改"
                out.append(Violation(f.label, self.type, f"{verb}「{f.label}」"))
        return out


class RuleTypes:
    """规则类型的登记表：以后加条件必填、格式校验、只读……在这里多一种。

    不认识的 type 发布时报错，不悄悄忽略：否则模板作者以为规则生效了。
    """

    known: ClassVar[dict[str, type[RequiredRule] | type[EditableRule]]] = {
        RequiredRule.type: RequiredRule,
        EditableRule.type: EditableRule,
    }

    @classmethod
    def parse(cls, raw: Mapping[str, Any]) -> RequiredRule | EditableRule | None:
        """类型不认识、阶段写错的返回 None，由 FormSpec.validate 说清楚。"""
        rule = cls.known.get(str(raw.get("type") or ""))
        stage = Stage.parse(raw)
        if rule is None or stage is None:
            return None
        return rule(stage, tuple(str(k) for k in raw.get("fields") or []))


def _stage_label(stage: Stage) -> str:
    return "发起" if stage.kind == "start" else str(stage.node)


def _issue(level: IssueLevel, message: str, form_field: str | None = None) -> Issue:
    return {
        "level": level,
        "message": message,
        "node": None,
        "field": "form",
        "form_field": form_field,
    }


# ───────────────────────────── 规范化


def normalize(raw: Any, node_ids: Iterable[str]) -> dict[str, Any]:
    """规范化：字段只留认识的属性；规则里删掉的节点、不存在的字段一起去掉。

    不认识的字段类型、规则类型原样留着，交给 validate 报错（不悄悄删掉）。
    """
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
            continue  # 节点删了：规则随之去掉
        rule = {"type": str(r.get("type") or ""), **(stage.json() if stage else {"stage": None})}
        rule["fields"] = list(
            dict.fromkeys(str(k) for k in r.get("fields") or [] if str(k) in keys)
        )
        rules.append(rule)
    return {"fields": [f.json() for f in fields], "rules": rules}


# ───────────────────────────── 表单定义


class FormSpec:
    """一份表单定义（流程锁定的版本里那份）。"""

    def __init__(self, raw: Mapping[str, Any] | None) -> None:
        raw = raw or {}
        self.fields = [FieldSpec.of(f) for f in raw.get("fields") or []]
        self._by_key = {f.key: f for f in self.fields}
        self._by_label = {f.label: f for f in self.fields}
        #: 认识的规则；不认识的类型、阶段写错的只在 validate 里报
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
        """这个阶段能改的字段；None = 不限（没有可改规则）。"""
        r = self._rule("editable", stage)
        return None if r is None else [f for f in self.fields if f.key in r.fields]

    def defaults(self) -> dict[str, Any]:
        return {f.key: f.default for f in self.fields if not empty(f.default)}

    # ── 发布校验

    def validate(self, node_ids: Iterable[str]) -> tuple[list[Issue], list[Issue]]:
        nodes = list(node_ids)
        issues: list[Issue] = []
        if len(self.fields) > FIELDS_MAX:
            issues.append(_issue("error", f"表单最多 {FIELDS_MAX} 个字段"))
        labels: set[str] = set()
        keys: set[str] = set()
        for i, f in enumerate(self.fields):
            key, label = f.key, f.label
            nm = f"「{label}」" if label else f"第 {i + 1} 个字段"
            if not label:
                issues.append(_issue("error", f"第 {i + 1} 个字段没有名称", key or None))
            elif len(label) > LABEL_MAX:
                issues.append(_issue("error", f"{nm}名称超过 {LABEL_MAX} 个字", key))
            elif label in labels:
                issues.append(_issue("error", f"字段名称{nm}重复", key))
            labels.add(label)
            if not key:
                issues.append(_issue("error", f"{nm}没有标识"))
            elif not KEY_PATTERN.match(key):
                issues.append(
                    _issue("error", f"{nm}的标识只能用小写字母、数字、下划线，字母开头", key)
                )
            elif key in keys:
                issues.append(_issue("error", f"标识「{key}」重复", key))
            keys.add(key)
            if f.type not in FIELD_TYPES:
                issues.append(
                    _issue(
                        "error",
                        f"{nm}的类型「{f.type}」不认识，可用：{'、'.join(FIELD_TYPES)}",
                        key,
                    )
                )
                continue
            issues.extend(f.validate(nm))
        seen: set[tuple[str, Stage]] = set()
        for i, r in enumerate(self._raw_rules):
            n = f"第 {i + 1} 条规则"
            if r.get("type") not in RuleTypes.known:
                issues.append(
                    _issue(
                        "error",
                        f"{n}的类型「{r.get('type')}」不认识，现在支持：{'、'.join(RuleTypes.known)}",
                    )
                )
                continue
            stage = Stage.parse(r)
            if stage is None or (stage.kind == "node" and stage.node not in nodes):
                issues.append(
                    _issue("error", f"{n}的阶段不对：写 start，或者写 node 加上存在的节点")
                )
                continue
            if (r["type"], stage) in seen:
                issues.append(_issue("error", f"{n}重复：同一阶段同一类型的规则只能有一条"))
            seen.add((r["type"], stage))
            missing = [k for k in r.get("fields") or [] if k not in self._by_key]
            if missing:
                issues.append(_issue("error", f"{n}里的字段不存在：{'、'.join(missing)}"))
            if not r.get("fields"):
                issues.append(_issue("warn", f"{n}还没有字段"))
        for rule in self.rules:
            issues.extend(rule.validate(self, nodes))
        if not self.fields:
            issues.append(_issue("warn", "表单还没有字段：流程页不显示表单，发起时只填标题"))
        return (
            [x for x in issues if x["level"] == "error"],
            [x for x in issues if x["level"] == "warn"],
        )

    # ── 名称换算、取值校验

    def resolve(
        self, changes: Mapping[str, Any], *, people: Mapping[str, str]
    ) -> tuple[dict[str, Any], list[Violation]]:
        """按名称传来的修改 → 按标识的存的值。people：成员账号 → 用户 id（可选的人）。"""
        out: dict[str, Any] = {}
        bad: list[Violation] = []
        for label, raw in changes.items():
            f = self.by_label(str(label))
            if f is None:
                bad.append(Violation(str(label), "field", f"表单里没有「{label}」这个字段"))
                continue
            try:
                out[f.key] = f.parse(raw, people)
            except ValueError as exc:
                bad.append(Violation(f.label, "value", f"「{f.label}」{exc}"))
        return out, bad

    def check(self, event: FormEvent) -> list[Violation]:
        """先按字段类型查改了的值，再逐条规则查；返回全部违规。"""
        out: list[Violation] = []
        for key in event.changed():
            f = self.field(key)
            if f is None:
                continue
            msg = f.check(event.after.get(key))
            if msg:
                out.append(Violation(f.label, "value", f"「{f.label}」{msg}"))
        for rule in self.rules:
            out.extend(rule.check(self, event))
        return out

    def text(self, f: FieldSpec, v: Any, names: Mapping[str, str]) -> str:
        """给人看的值（记录、开工指令、卡片）。names：用户 id → 名字。"""
        if empty(v):
            return "（空）"
        items = v if isinstance(v, list) else [v]
        match f.type:
            case "member":
                return "、".join(names.get(str(x), str(x)) for x in items)
            case "boolean":
                return YES if v else NO
            case "number":
                return f"{_num(v)}{' ' + f.unit if f.unit else ''}"
            case _:
                return "、".join(str(x) for x in items)

    def input_value(self, f: FieldSpec, v: Any, accounts: Mapping[str, str]) -> Any:
        """存的值 → 接口里的写法（读表单给前端和数字员工；改的时候原样传回来）。"""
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


def _num(v: Any) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
