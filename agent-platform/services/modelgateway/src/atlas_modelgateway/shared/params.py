from __future__ import annotations

import copy
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from ..i18n import t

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
            t("param.thinking"),
            t("param.thinkingAbout"),
            choices=THINKING_MODES,
            choice_labels={
                "adaptive": t("param.adaptive"),
                "budget": t("param.byBudget"),
                "off": t("param.off"),
            },
        ),
        GenericKey(
            "thinking_budget",
            ValueType.INT,
            t("param.budget"),
            t("param.budgetAbout"),
            minimum=MIN_THINKING_BUDGET,
            maximum=1_000_000,
            placeholder_only=True,
        ),
        GenericKey(
            "effort",
            ValueType.ENUM,
            t("param.effort"),
            t("param.effortAbout"),
            choices=EFFORT_LEVELS,
            choice_labels={
                "low": t("param.low"),
                "medium": t("param.medium"),
                "high": t("param.high"),
                "xhigh": t("param.xhigh"),
                "max": t("param.max"),
            },
        ),
        GenericKey(
            "temperature",
            ValueType.FLOAT,
            t("param.temperature"),
            t("param.temperatureAbout"),
            minimum=0,
            maximum=2,
        ),
        GenericKey("top_p", ValueType.FLOAT, "top_p", t("param.topPAbout"), minimum=0, maximum=1),
        GenericKey("top_k", ValueType.INT, "top_k", t("param.topKAbout"), minimum=1, maximum=1000),
        GenericKey(
            "thinking_display",
            ValueType.ENUM,
            t("param.display"),
            t("param.displayAbout"),
            choices=("summarized", "omitted"),
            choice_labels={"summarized": t("param.summarized"), "omitted": t("param.omitted")},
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
        name = s.key or t("param.noKey")
        if s.key in seen:
            problems.append(t("param.twice", name=name))
            continue
        seen.add(s.key)
        if s.custom:
            if not _CUSTOM_KEY.match(s.key):
                problems.append(t("param.badKey", name=name))
            elif s.key in GENERIC_KEYS:
                problems.append(t("param.sameAsCommon", name=name))
            if not _FIELD_PATH.match(s.field):
                problems.append(
                    t(
                        "param.fieldRequired",
                        name=name,
                    )
                )
            if s.type is ValueType.ENUM and not s.choices:
                problems.append(t("param.choicesRequired", name=name))
            if s.type is ValueType.ENUM and not all(isinstance(c, str) for c in s.choices):
                problems.append(t("param.choicesText", name=name))
        else:
            g = GENERIC_KEYS.get(s.key)
            if g is None:
                problems.append(t("param.unknownCommon", name=name))
                continue
            if g.type is ValueType.ENUM:
                extra = [c for c in s.choices if c not in g.choices]
                if extra:
                    problems.append(
                        t(
                            "param.badOptions",
                            param=g.label,
                            options=list(g.choices),
                        )
                    )
            elif s.choices:
                problems.append(t("param.numberNoOptions", param=g.label))
        low, high = s.bounds
        if s.value_type in (ValueType.INT, ValueType.FLOAT):
            g = s.generic
            if g is not None and (
                (s.minimum is not None and g.minimum is not None and s.minimum < g.minimum)
                or (s.maximum is not None and g.maximum is not None and s.maximum > g.maximum)
            ):
                problems.append(
                    t(
                        "param.outOfBounds",
                        param=g.label,
                        least=g.minimum,
                        most=g.maximum,
                    )
                )
            if low is not None and high is not None and low > high:
                problems.append(t("param.minOverMax", name=name))
        if s.default is not None and not s.accepts(s.default):
            problems.append(t("param.badDefault", name=name, value=repr(s.default)))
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
            notes.append(t("param.notRegistered", param=key))
            continue
        if spec.custom and not spec.applies_to(account):
            notes.append(t("param.notOnRoute", param=key))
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
                    t(
                        "param.useDefault",
                        param=spec.key,
                        value=repr(rejected[spec.key]),
                        default=repr(spec.default),
                    )
                )
                values[spec.key] = spec.coerce(spec.default)
            else:
                notes.append(
                    t(
                        "param.dropped",
                        param=spec.key,
                        value=repr(rejected[spec.key]),
                    )
                )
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
            notes.append(t("param.budgetNoRoom"))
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
        notes.append(t("param.effortLowered", most=off_max_effort, effort=effort))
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
        problems.append(t("style.baseMissing", style=style.base))
    if style.base == style.code:
        problems.append(t("style.baseSelf"))
    for fmt, keys in style.templates.items():
        if fmt not in _FORMATS:
            problems.append(t("style.unknownFormat", format=fmt, formats=list(_FORMATS)))
            continue
        if not isinstance(keys, Mapping):
            problems.append(t("style.badShape", where=fmt))
            continue
        for key, table in keys.items():
            g = GENERIC_KEYS.get(key)
            if g is None:
                problems.append(
                    t(
                        "style.unknownParam",
                        where=fmt,
                        param=key,
                    )
                )
                continue
            if g.placeholder_only:
                problems.append(
                    t(
                        "style.notAlone",
                        where=fmt,
                        param=g.label,
                        placeholder=f"{{{key}}}",
                    )
                )
                continue
            where = t("style.where", format=fmt, param=g.label)
            if not isinstance(table, Mapping) or not table:
                problems.append(t("style.fragmentRequired", where=where))
                continue
            for value, fragment in table.items():
                if value != ANY_VALUE and (g.type is not ValueType.ENUM or value not in g.choices):
                    problems.append(
                        t(
                            "style.unknownValue",
                            where=where,
                            value=value,
                        )
                    )
                if not isinstance(fragment, Mapping):
                    problems.append(t("style.fragmentNotObject", where=where, value=value))
                    continue
                for name in _placeholders(fragment):
                    if name != "value" and name not in GENERIC_KEYS:
                        problems.append(
                            t(
                                "style.unknownPlaceholder",
                                where=where,
                                value=value,
                                placeholder=f"{{{name}}}",
                            )
                        )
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
    label = style.name or style.code if style is not None else t("style.missing")
    for key, value in values.items():
        if key in custom_fields:
            deep_merge(out, _at_path(custom_fields[key], value))
            continue
        g = GENERIC_KEYS.get(key)
        if g is None or g.placeholder_only:
            continue
        table = style.table(fmt, key) if style is not None else None
        if not table:
            notes.append(
                t(
                    "style.paramUndefined",
                    style=label,
                    format=fmt,
                    label=g.label,
                    param=key,
                )
            )
            continue
        fragment = table.get(str(value)) if isinstance(value, str) else None
        if fragment is None:
            fragment = table.get(ANY_VALUE)
        if fragment is None:
            notes.append(
                t(
                    "style.valueUndefined",
                    style=label,
                    format=fmt,
                    param=f"{key}={value}",
                )
            )
            continue
        try:
            deep_merge(out, _fill(fragment, value, values))
        except _Missing as missing:
            notes.append(
                t(
                    "style.valueMissing",
                    style=label,
                    param=f"{key}={value}",
                    needed=missing.name,
                )
            )
    return Rendered(out, tuple(notes))
