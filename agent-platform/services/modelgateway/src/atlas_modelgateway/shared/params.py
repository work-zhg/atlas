from __future__ import annotations

import copy
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

__all__ = [
    "DEFAULT_THINKING_BUDGET",
    "EFFORT_LEVELS",
    "GENERIC_KEYS",
    "MIN_THINKING_BUDGET",
    "THINKING_MODES",
    "GenericKey",
    "ParamSpec",
    "ParamStyle",
    "Rendered",
    "Resolved",
    "ValueType",
    "deep_merge",
    "normalize",
    "render",
    "resolve_style",
    "spec_problems",
    "style_problems",
]

THINKING_MODES = ("adaptive", "budget", "off")
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_THINKING_BUDGET = 16_000
MIN_THINKING_BUDGET = 1_024

_FORMATS = ("anthropic", "openai", "google")
_CUSTOM_KEY = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_FIELD_PATH = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,7}$")
_PLACEHOLDER = re.compile(r"^\{([a-z_]+)\}$")
ANY_VALUE = "*"


class ValueType(StrEnum):
    ENUM = "enum"
    INT = "int"
    FLOAT = "float"
    BOOL = "bool"
    STRING = "string"


@dataclass(frozen=True)
class GenericKey:
    key: str
    type: ValueType
    label: str
    description: str
    choices: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    placeholder_only: bool = False
    choice_labels: Mapping[str, str] = field(default_factory=dict)


GENERIC_KEYS: dict[str, GenericKey] = {
    g.key: g
    for g in (
        GenericKey(
            "thinking",
            ValueType.ENUM,
            "思考",
            "adaptive 由模型自己决定想多少；budget 按思考额度想；off 不思考",
            choices=THINKING_MODES,
            choice_labels={"adaptive": "按需思考", "budget": "按额度思考", "off": "不思考"},
        ),
        GenericKey(
            "thinking_budget",
            ValueType.INT,
            "思考额度",
            "thinking=budget 时最多用多少 token 思考（要小于最大输出）",
            minimum=MIN_THINKING_BUDGET,
            maximum=1_000_000,
            placeholder_only=True,
        ),
        GenericKey(
            "effort",
            ValueType.ENUM,
            "思考力度",
            "越高想得越多、越慢",
            choices=EFFORT_LEVELS,
            choice_labels={
                "low": "低",
                "medium": "中",
                "high": "高",
                "xhigh": "很高",
                "max": "最高",
            },
        ),
        GenericKey(
            "temperature",
            ValueType.FLOAT,
            "温度",
            "越高回答越发散",
            minimum=0,
            maximum=2,
        ),
        GenericKey("top_p", ValueType.FLOAT, "top_p", "核采样的累计概率", minimum=0, maximum=1),
        GenericKey(
            "top_k", ValueType.INT, "top_k", "只从概率最高的 k 个词里选", minimum=1, maximum=1000
        ),
        GenericKey(
            "thinking_display",
            ValueType.ENUM,
            "思考正文",
            "summarized 给思考的摘要；omitted 只给签名（思考开着时才有意义）",
            choices=("summarized", "omitted"),
            choice_labels={"summarized": "给摘要", "omitted": "不给正文"},
        ),
    )
}


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


@dataclass(frozen=True)
class ParamSpec:
    key: str
    custom: bool = False
    type: ValueType = ValueType.STRING
    choices: tuple[Any, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    default: Any = None
    label: str = ""
    description: str = ""
    field: str = ""
    accounts: tuple[str, ...] = ()

    @property
    def generic(self) -> GenericKey | None:
        return None if self.custom else GENERIC_KEYS.get(self.key)

    @property
    def value_type(self) -> ValueType:
        g = self.generic
        return g.type if g is not None else self.type

    @property
    def allowed(self) -> tuple[Any, ...]:
        if self.choices:
            return self.choices
        g = self.generic
        return g.choices if g is not None else ()

    @property
    def bounds(self) -> tuple[float | None, float | None]:
        g = self.generic
        low = self.minimum if self.minimum is not None else (g.minimum if g else None)
        high = self.maximum if self.maximum is not None else (g.maximum if g else None)
        return low, high

    def applies_to(self, account: str) -> bool:
        return not self.accounts or account in self.accounts

    def accepts(self, value: Any) -> bool:
        match self.value_type:
            case ValueType.ENUM:
                return isinstance(value, str) and value in self.allowed
            case ValueType.BOOL:
                return isinstance(value, bool)
            case ValueType.STRING:
                return isinstance(value, str) and (not self.allowed or value in self.allowed)
            case ValueType.INT | ValueType.FLOAT:
                num = _number(value)
                if num is None or (self.value_type is ValueType.INT and not num.is_integer()):
                    return False
                low, high = self.bounds
                return (low is None or num >= low) and (high is None or num <= high)

    def coerce(self, value: Any) -> Any:
        if self.value_type is ValueType.INT:
            return int(value)
        if self.value_type is ValueType.FLOAT:
            return float(value)
        return value

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"key": self.key}
        if self.custom:
            out |= {"custom": True, "type": self.type.value, "field": self.field}
            if self.accounts:
                out["accounts"] = list(self.accounts)
        if self.choices:
            out["choices"] = list(self.choices)
        if self.minimum is not None:
            out["minimum"] = self.minimum
        if self.maximum is not None:
            out["maximum"] = self.maximum
        if self.default is not None:
            out["default"] = self.default
        if self.label:
            out["label"] = self.label
        if self.description:
            out["description"] = self.description
        return out

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> ParamSpec:
        custom = bool(raw.get("custom"))
        generic = None if custom else GENERIC_KEYS.get(str(raw.get("key") or ""))
        kind = generic.type if generic is not None else ValueType(str(raw.get("type") or "string"))
        return cls(
            key=str(raw.get("key") or ""),
            custom=custom,
            type=kind,
            choices=tuple(raw.get("choices") or ()),
            minimum=_number(raw.get("minimum")),
            maximum=_number(raw.get("maximum")),
            default=raw.get("default"),
            label=str(raw.get("label") or ""),
            description=str(raw.get("description") or ""),
            field=str(raw.get("field") or "") if custom else "",
            accounts=tuple(str(r) for r in (raw.get("accounts") or ())) if custom else (),
        )

    def describe(self) -> dict[str, Any]:
        g = self.generic
        low, high = self.bounds
        out: dict[str, Any] = {
            "key": self.key,
            "custom": self.custom,
            "type": self.value_type.value,
            "label": self.label or (g.label if g else self.key),
            "description": self.description or (g.description if g else ""),
        }
        if self.allowed:
            out["choices"] = list(self.allowed)
            if g is not None and g.choice_labels:
                out["choice_labels"] = {c: g.choice_labels.get(c, c) for c in self.allowed}
        if self.value_type in (ValueType.INT, ValueType.FLOAT):
            out["minimum"], out["maximum"] = low, high
        if self.default is not None:
            out["default"] = self.default
        return out


def spec_problems(specs: Sequence[ParamSpec]) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()
    for s in specs:
        name = s.key or "（没填 key）"
        if s.key in seen:
            problems.append(f"参数 {name} 登记了两次")
            continue
        seen.add(s.key)
        if s.custom:
            if not _CUSTOM_KEY.match(s.key):
                problems.append(f"自定义参数 {name}：key 只能用小写字母、数字、下划线，以字母开头")
            elif s.key in GENERIC_KEYS:
                problems.append(f"自定义参数 {name} 和通用参数重名，直接登记通用参数")
            if not _FIELD_PATH.match(s.field):
                problems.append(f"自定义参数 {name}：要写到上游请求的哪个字段（如 enable_search）")
            if s.type is ValueType.ENUM and not s.choices:
                problems.append(f"自定义参数 {name}：枚举要填可选值")
            if s.type is ValueType.ENUM and not all(isinstance(c, str) for c in s.choices):
                problems.append(f"自定义参数 {name}：可选值只能是文字")
        else:
            g = GENERIC_KEYS.get(s.key)
            if g is None:
                problems.append(f"没有叫 {name} 的通用参数；厂商私有的能力请登记成自定义参数")
                continue
            if g.type is ValueType.ENUM:
                extra = [c for c in s.choices if c not in g.choices]
                if extra:
                    problems.append(f"{g.label}的可选值只能从 {'、'.join(g.choices)} 里选")
            elif s.choices:
                problems.append(f"{g.label}是数值，不填可选值")
        low, high = s.bounds
        if s.value_type in (ValueType.INT, ValueType.FLOAT):
            g = s.generic
            if g is not None and (
                (s.minimum is not None and g.minimum is not None and s.minimum < g.minimum)
                or (s.maximum is not None and g.maximum is not None and s.maximum > g.maximum)
            ):
                problems.append(f"{g.label}的范围只能在 {g.minimum}–{g.maximum} 之间")
            if low is not None and high is not None and low > high:
                problems.append(f"参数 {name}：最小值大于最大值")
        if s.default is not None and not s.accepts(s.default):
            problems.append(f"参数 {name}：默认值 {s.default!r} 不在登记的范围里")
    return problems


@dataclass(frozen=True)
class Resolved:
    values: dict[str, Any]
    notes: tuple[str, ...] = ()


def normalize(
    requested: Mapping[str, Any],
    specs: Sequence[ParamSpec],
    *,
    account: str,
    max_output: int | None = None,
    off_max_effort: str | None = None,
) -> Resolved:
    by_key = {s.key: s for s in specs}
    values: dict[str, Any] = {}
    notes: list[str] = []
    rejected: dict[str, Any] = {}
    for key, value in requested.items():
        if value is None:
            continue
        spec = by_key.get(key)
        if spec is None:
            notes.append(f"{key}：模型没登记，不传")
            continue
        if spec.custom and not spec.applies_to(account):
            notes.append(f"{key}：这条线路不用，不传")
            continue
        if not spec.accepts(value):
            rejected[key] = value
            continue
        values[key] = spec.coerce(value)
    for spec in specs:
        if spec.key in values or (spec.custom and not spec.applies_to(account)):
            continue
        if spec.key in rejected:
            if spec.default is not None:
                notes.append(
                    f"{spec.key}={rejected[spec.key]!r} 不在登记的范围里，用默认值 {spec.default!r}"
                )
                values[spec.key] = spec.coerce(spec.default)
            else:
                notes.append(f"{spec.key}={rejected[spec.key]!r} 不在登记的范围里，不传")
            continue
        if spec.default is not None:
            values[spec.key] = spec.coerce(spec.default)

    thinking = values.get("thinking")
    if thinking == "budget":
        budget = int(values.get("thinking_budget") or DEFAULT_THINKING_BUDGET)
        if max_output and budget >= max_output:
            budget = max_output - 1
        if budget >= MIN_THINKING_BUDGET:
            values["thinking_budget"] = budget
        else:
            notes.append("最大输出太小，放不下思考额度，思考不传")
            values.pop("thinking", None)
            values.pop("thinking_budget", None)
            thinking = None
    else:
        values.pop("thinking_budget", None)
    if thinking not in ("adaptive", "budget"):
        values.pop("thinking_display", None)
    effort = values.get("effort")
    if (
        thinking == "off"
        and isinstance(effort, str)
        and off_max_effort in EFFORT_LEVELS
        and effort in EFFORT_LEVELS
        and EFFORT_LEVELS.index(effort) > EFFORT_LEVELS.index(off_max_effort)
    ):
        notes.append(f"关闭思考时力度最高 {off_max_effort}，从 {effort} 降下来")
        values["effort"] = off_max_effort
    return Resolved(values, tuple(notes))


@dataclass(frozen=True)
class ParamStyle:
    code: str
    name: str = ""
    description: str = ""
    base: str | None = None
    templates: Mapping[str, Mapping[str, Mapping[str, Any]]] = field(default_factory=dict)

    def table(self, fmt: str, key: str) -> Mapping[str, Any] | None:
        return (self.templates.get(fmt) or {}).get(key)


def resolve_style(code: str, styles: Mapping[str, ParamStyle]) -> ParamStyle | None:
    style = styles.get(code)
    if style is None:
        return None
    merged: dict[str, dict[str, Mapping[str, Any]]] = {}
    chain: list[ParamStyle] = []
    seen: set[str] = set()
    current: ParamStyle | None = style
    while current is not None and current.code not in seen:
        seen.add(current.code)
        chain.append(current)
        current = styles.get(current.base) if current.base else None
    for s in reversed(chain):
        for fmt, keys in s.templates.items():
            merged.setdefault(fmt, {}).update(keys)
    return ParamStyle(style.code, style.name, style.description, None, merged)


def style_problems(style: ParamStyle, known: Iterable[str]) -> list[str]:
    problems: list[str] = []
    if style.base and style.base not in set(known):
        problems.append(f"继承的映射 {style.base} 不存在")
    if style.base == style.code:
        problems.append("不能继承自身")
    for fmt, keys in style.templates.items():
        if fmt not in _FORMATS:
            problems.append(f"没有 {fmt} 格式（只有 {'、'.join(_FORMATS)}）")
            continue
        if not isinstance(keys, Mapping):
            problems.append(f"{fmt}：应该是「通用参数 → 取值 → 片段」")
            continue
        for key, table in keys.items():
            g = GENERIC_KEYS.get(key)
            if g is None:
                problems.append(
                    f"{fmt}：通用参数 {key} 不存在（自定义参数不需要映射，登记时直接填写字段）"
                )
                continue
            if g.placeholder_only:
                problems.append(
                    f"{fmt}：{g.label}不能单独映射，请在思考的 budget 片段中使用 {{{key}}}"
                )
                continue
            if not isinstance(table, Mapping) or not table:
                problems.append(f"{fmt} · {g.label}：至少填写一个取值的片段")
                continue
            for value, fragment in table.items():
                if value != ANY_VALUE and (g.type is not ValueType.ENUM or value not in g.choices):
                    problems.append(f"{fmt} · {g.label}：取值 {value} 不认识（只能写可选值或 *）")
                if not isinstance(fragment, Mapping):
                    problems.append(f"{fmt} · {g.label} · {value}：片段要是 JSON 对象")
                    continue
                for name in _placeholders(fragment):
                    if name != "value" and name not in GENERIC_KEYS:
                        problems.append(f"{fmt} · {g.label} · {value}：占位符 {{{name}}} 不认识")
    return problems


def _placeholders(fragment: Any) -> set[str]:
    if isinstance(fragment, str):
        m = _PLACEHOLDER.match(fragment)
        return {m.group(1)} if m else set()
    if isinstance(fragment, Mapping):
        return set().union(*(_placeholders(v) for v in fragment.values())) if fragment else set()
    if isinstance(fragment, list):
        return set().union(*(_placeholders(v) for v in fragment)) if fragment else set()
    return set()


class _Missing(Exception):
    def __init__(self, name: str) -> None:
        self.name = name


def _fill(fragment: Any, value: Any, values: Mapping[str, Any]) -> Any:
    if isinstance(fragment, str):
        m = _PLACEHOLDER.match(fragment)
        if m is None:
            return fragment
        name = m.group(1)
        if name == "value":
            return value
        if name not in values:
            raise _Missing(name)
        return values[name]
    if isinstance(fragment, Mapping):
        return {k: _fill(v, value, values) for k, v in fragment.items()}
    if isinstance(fragment, list):
        return [_fill(v, value, values) for v in fragment]
    return copy.deepcopy(fragment)


def deep_merge(base: dict[str, Any], extra: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in extra.items():
        current = base.get(key)
        if isinstance(current, dict) and isinstance(value, Mapping):
            deep_merge(current, value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def _at_path(path: str, value: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    node = out
    parts = path.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value
    return out


@dataclass(frozen=True)
class Rendered:
    fragment: dict[str, Any]
    notes: tuple[str, ...] = ()


def render(
    values: Mapping[str, Any],
    style: ParamStyle | None,
    fmt: str,
    custom_fields: Mapping[str, str],
) -> Rendered:
    out: dict[str, Any] = {}
    notes: list[str] = []
    label = style.name or style.code if style is not None else "（无映射）"
    for key, value in values.items():
        if key in custom_fields:
            deep_merge(out, _at_path(custom_fields[key], value))
            continue
        g = GENERIC_KEYS.get(key)
        if g is None or g.placeholder_only:
            continue
        table = style.table(fmt, key) if style is not None else None
        if not table:
            notes.append(f"映射「{label}」未定义 {fmt} 格式的{g.label}，{key} 不传")
            continue
        fragment = table.get(str(value)) if isinstance(value, str) else None
        if fragment is None:
            fragment = table.get(ANY_VALUE)
        if fragment is None:
            notes.append(f"映射「{label}」未定义 {fmt} 格式的 {key}={value}，不传")
            continue
        try:
            deep_merge(out, _fill(fragment, value, values))
        except _Missing as missing:
            notes.append(f"映射「{label}」的 {key}={value} 需要 {missing.name}，本次请求没有，不传")
    return Rendered(out, tuple(notes))
