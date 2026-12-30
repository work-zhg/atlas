from __future__ import annotations

from ..i18n import t
from ..rules import Node, ValueName, parse, to_promql, to_text
from .definition import Definition, Rule

__all__ = ["alert_expression", "condition_text", "tree"]


def tree(definition: Definition, rule: Rule) -> Node:
    return parse(rule.expression, [v.column for v in definition.values])


def condition_text(definition: Definition, rule: Rule) -> str:
    names = {v.column: ValueName(v.title, v.unit) for v in definition.values}
    text = to_text(tree(definition, rule), names)
    if not rule.hold_minutes:
        return text
    return t("condition.held", condition=text, count=rule.hold_minutes)


def alert_expression(definition: Definition, rule: Rule) -> str:
    return to_promql(
        tree(definition, rule),
        labels=[d.column for d in definition.dimensions],
        metric=lambda _: definition.query,
    )
