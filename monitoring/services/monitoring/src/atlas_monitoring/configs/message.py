"""对方收到的那条消息。预览和真的发出去用的是同一份。

【严重】企业本月模型费用偏高
企业甲 / 模型 A：模型费用 8,030 元，调用次数 51,200 次
触发条件：模型费用 > 8,000 元 且 调用次数 > 50,000 次
查看：https://…
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..rules import ExpressionError
from ..rules.text import amount
from .compile import condition_text
from .definition import Definition, Level

__all__ = ["Firing", "Message", "compose", "object_name"]

#: 一条消息里最多列几个对象，其余只说个数：群机器人的消息有长度上限
MAX_OBJECTS = 15

_LEVEL = {Level.CRITICAL: "严重", Level.WARNING: "警告"}


@dataclass(frozen=True)
class Firing:
    """一个触发了的对象。"""

    rule_id: str
    #: 维度的列名 → 取值
    labels: Mapping[str, str]
    #: 值的列名 → 数；查不到就是空的
    values: Mapping[str, float | None]


@dataclass(frozen=True)
class Message:
    title: str
    body: str


def object_name(definition: Definition, labels: Mapping[str, str]) -> str:
    return " / ".join(labels.get(d.column) or "—" for d in definition.dimensions) or "全平台"


def compose(
    definition: Definition,
    firings: Sequence[Firing],
    level: Level,
    *,
    link: str = "",
    recovered: bool = False,
) -> Message:
    lines: list[str] = []
    for firing in firings[:MAX_OBJECTS]:
        name = object_name(definition, firing.labels)
        numbers = "，".join(
            f"{v.title} {amount(number, v.unit)}"
            for v in definition.values
            if (number := firing.values.get(v.column)) is not None
        )
        lines.append(f"{name}：{numbers}" if numbers else name)
    if len(firings) > MAX_OBJECTS:
        lines.append(f"……共 {len(firings)} 个对象")
    triggered = {f.rule_id for f in firings}
    for rule in definition.rules:
        if rule.id not in triggered:
            continue
        try:
            text = condition_text(definition, rule)
        except ExpressionError:  # 草稿预览时可能还没写对
            text = rule.expression
        lines.append(f"触发条件（{rule.name}）：{text}")
    if link:
        lines.append(f"查看：{link}")
    tag = "已恢复" if recovered else _LEVEL[level]
    return Message(f"【{tag}】{definition.name}", "\n".join(lines))
