from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo

from atlas_base import LOCALES, lined, localize

from ..i18n import t
from ..rules import LEVEL_TITLES, Level

__all__ = ["Item", "Told", "Words", "compose", "compose_rest", "split_link"]

ITEMS_MAX = 5


@dataclass(frozen=True)
class Words:
    title: str
    body: str

    def to(self, locale: str) -> Words:
        return Words(localize(self.title, locale), localize(self.body, locale))


@dataclass(frozen=True)
class Item:
    name: str
    value: str


@dataclass(frozen=True)
class Told:
    rule: str
    level: Level
    items: Sequence[Item]
    conditions: Sequence[str]
    since: datetime | None = None
    until: datetime | None = None
    recovered: bool = False


def compose(told: Told, zone: tzinfo, link: str = "") -> Words:
    lines: list[str] = [_line(i) for i in told.items[:ITEMS_MAX] if i.name or i.value]
    if len(told.items) > ITEMS_MAX:
        lines.append(t("message.moreItems", count=len(told.items) - ITEMS_MAX))
    lines += [t("message.condition", condition=c) for c in dict.fromkeys(told.conditions)]
    if told.since is not None:
        lines.append(t("message.startedAt", at=f"{told.since.astimezone(zone):%Y-%m-%d %H:%M}"))
    if told.until is not None:
        lines.append(t("message.dataUntil", at=f"{told.until.astimezone(zone):%Y-%m-%d %H:%M}"))
    if link:
        lines.append(_link_line(link))
    tag = t("message.resolved") if told.recovered else LEVEL_TITLES[told.level]
    return Words(t("message.title", tag=tag, name=told.rule), lined(lines))


def _line(item: Item) -> str:
    if not item.name or not item.value:
        return t("message.single", said=item.name or item.value)
    return t("message.item", name=item.name, value=item.value)


def compose_rest(count: int, link: str) -> Words:
    lines: list[str] = [t("message.restBody")]
    if link:
        lines.append(_link_line(link))
    return Words(t("message.rest", count=count), lined(lines))


def _link_line(url: str) -> str:
    return t("message.link", url=url)


def split_link(body: str) -> tuple[str, str]:
    rest, _, last = body.rpartition("\n")
    for locale in LOCALES:
        before = localize(_link_line(""), locale)
        if rest and last.startswith((f"{before}http://", f"{before}https://")):
            return rest, last.removeprefix(before)
    return body, ""
