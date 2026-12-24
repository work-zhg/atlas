"""一条规则翻成中文、翻成 Prometheus 要算的那句 PromQL。"""

from __future__ import annotations

from uuid import UUID

from ..metrics import Source, label_of, metric_name
from ..rules import Node, ValueName, parse, to_promql, to_text
from .definition import Definition, Rule

__all__ = ["alert_expression", "alert_labels", "condition_text", "tree"]


def tree(definition: Definition, rule: Rule) -> Node:
    """写错了抛 ExpressionError。"""
    return parse(rule.expression, [v.column for v in definition.values])


def condition_text(definition: Definition, rule: Rule) -> str:
    names = {v.column: ValueName(v.title, v.unit) for v in definition.values}
    text = to_text(tree(definition, rule), names)
    return f"{text}，持续 {rule.hold_minutes} 分钟" if rule.hold_minutes else text


def alert_labels(definition: Definition) -> dict[str, str]:
    """告警带的标签名 → 维度的列名。"""
    sql = definition.source is Source.SQL
    return {label_of(d.column) if sql else d.column: d.column for d in definition.dimensions}


def alert_expression(definition: Definition, rule: Rule, config_uuid: UUID) -> str:
    def metric(column: str) -> str:
        if definition.source is Source.PROMQL:
            return definition.query
        return f'{metric_name(column)}{{config="{config_uuid}"}}'

    return to_promql(tree(definition, rule), labels=[*alert_labels(definition)], metric=metric)
