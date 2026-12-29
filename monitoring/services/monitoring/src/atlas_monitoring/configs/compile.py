from __future__ import annotations

from uuid import UUID

from ..i18n import t
from ..metrics import Source, label_of, metric_name
from ..rules import Node, ValueName, parse, to_promql, to_text
from .definition import Definition, Rule

__all__ = ["alert_expression", "alert_labels", "condition_text", "tree"]


def tree(definition: Definition, rule: Rule) -> Node:
    return parse(rule.expression, [v.column for v in definition.values])


def condition_text(definition: Definition, rule: Rule) -> str:
    names = {v.column: ValueName(v.title, v.unit) for v in definition.values}
    text = to_text(tree(definition, rule), names)
    if not rule.hold_minutes:
        return text
    return t("condition.held", condition=text, count=rule.hold_minutes)


def alert_labels(definition: Definition) -> dict[str, str]:
    sql = definition.source is Source.SQL
    return {label_of(d.column) if sql else d.column: d.column for d in definition.dimensions}


def alert_expression(definition: Definition, rule: Rule, config_uuid: UUID) -> str:
    def metric(column: str) -> str:
        if definition.source is Source.PROMQL:
            return definition.query
        return f'{metric_name(column)}{{config="{config_uuid}"}}'

    return to_promql(tree(definition, rule), labels=[*alert_labels(definition)], metric=metric)
