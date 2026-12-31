from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import yaml
from atlas_base import localize

from ..alerts.alertmanager import ORIGIN
from ..rules import condition_text, used_columns
from ..rules.engines import alerting_expression
from ..rules.live import LiveRule
from ..rules.text import ValueName

__all__ = ["REVISION_RULE", "BuiltinWords", "RuleFile", "render"]

REVISION_RULE = "biz_rules_revision"
_SUFFIXES = {"zh-CN": "", "en-US": "_en"}
_OBJECT = '{{ range $k, $v := .Labels }}{{ if ne $k "__name__" }}{{ $v }} {{ end }}{{ end }}'
_SAME_OBJECT = "{{ range $k, $v := .Labels }}{{ $k }}={{ $v }};{{ end }}"


@dataclass(frozen=True)
class BuiltinWords:
    names: Mapping[str, str] = field(default_factory=dict)
    causes: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RuleFile:
    revision: str
    text: str


def render(lives: Iterable[LiveRule], builtin: BuiltinWords) -> RuleFile:
    groups = [
        {
            "name": f"biz/{live.rule_uuid}",
            "rules": [_rule(live, i, builtin) for i in range(len(live.definition.conditions))],
        }
        for live in sorted(lives, key=lambda x: x.rule_uuid)
    ]
    revision = hashlib.sha256(json.dumps(groups, ensure_ascii=False).encode()).hexdigest()[:16]
    mark = {"record": REVISION_RULE, "expr": "vector(1)", "labels": {"revision": revision}}
    body = {"groups": [{"name": "biz-revision", "rules": [mark]}, *groups]}
    text = yaml.safe_dump(body, allow_unicode=True, sort_keys=False, width=1000)
    return RuleFile(revision, f"# 由监控告警服务生成，不要手改：下一次发布会整份覆盖\n{text}")


def _rule(live: LiveRule, index: int, builtin: BuiltinWords) -> dict[str, Any]:
    d, code = live.definition, live.builtin_code or ""
    condition = d.conditions[index]
    out: dict[str, Any] = {"alert": str(live.name), "expr": alerting_expression(d, index)}
    if condition.hold_minutes:
        out["for"] = f"{condition.hold_minutes}m"
    out["labels"] = {
        "origin": ORIGIN,
        "rule": str(live.rule_uuid),
        "hit": str(index),
        "severity": condition.level.value,
    }
    if code:
        out["labels"] |= {"builtin": code, "same_object": _SAME_OBJECT}
    if cause := builtin.causes.get(code):
        out["labels"]["cause"] = cause
    out["annotations"] = _annotations(live, index, _shown(live.name, builtin.names.get(code)))
    return out


def _shown(name: str, default: str | None) -> str:
    return default if default is not None and str(default) == name else name


def _annotations(live: LiveRule, index: int, name: str) -> dict[str, str]:
    d = live.definition
    shown = next((c.shown for c in used_columns(d)), ValueName(""))
    said = condition_text(d, d.conditions[index])
    out = {}
    for locale, suffix in _SUFFIXES.items():
        title, unit = localize(shown.name, locale), localize(shown.unit, locale)
        gap = "" if unit in ("", "%") else " "
        value = f'{_plain(title)} {{{{ printf "%.4g" .Value }}}}{gap}{_plain(unit)}'
        wrapped = ("（{}）" if locale == "zh-CN" else " ({})").format(
            _plain(localize(said, locale))
        )
        out[f"title{suffix}"] = _plain(localize(name, locale))
        out[f"summary{suffix}"] = f"{_OBJECT}{value}{wrapped}"
    return out


def _plain(text: str) -> str:
    return text.replace("{{", "{ {")
