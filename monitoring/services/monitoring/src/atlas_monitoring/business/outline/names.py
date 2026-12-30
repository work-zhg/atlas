from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from uuid import UUID

from atlas_base import listed

from ...errors import Invalid
from ...i18n import t
from ..access import Member
from ..catalog import Breakdown, Catalog, Found, Table, spoken
from ..channels import ChannelView
from ..definition import Picked
from ..model import Source
from ..numbers import Numbers
from ..readings import Readings

__all__ = ["Names"]

_SIMILAR = 5


def _fold(said: str) -> str:
    return "".join(said.split()).casefold()


def _says(said: str, key: str, wording: Mapping[str, str]) -> bool:
    return _fold(said) in {_fold(key), *map(_fold, wording.values())}


class Names:
    def __init__(
        self,
        who: Member,
        source: Source,
        catalog: Catalog,
        channels: Sequence[ChannelView],
        readings: Readings,
    ) -> None:
        self.catalog = catalog
        self.source = source
        self.channels = {c.row.channel_uuid: c for c in channels}
        self._who = who
        self._readings = readings

    @property
    def seen(self) -> list[Found]:
        return [
            Found(table, metric)
            for table in self.catalog.tables
            for metric in table.metrics
            if metric.category in self._who.sees
        ]

    def metric(self, said: str) -> Found:
        for found in self.seen:
            if _says(said, found.metric.key, found.metric.title):
                return found
        choices = listed(spoken(f.metric.title) for f in self.seen)
        raise Invalid("OUTLINE_UNKNOWN", t("outline.noMetric", metric=said, choices=choices))

    def dimension(self, table: Table, said: str) -> Breakdown:
        for dimension in table.dimensions:
            if _says(said, dimension.key, dimension.title):
                return dimension
        choices = listed(spoken(d.title) for d in table.dimensions)
        raise Invalid("OUTLINE_UNKNOWN", t("outline.noDimension", dimension=said, choices=choices))

    def channel_uuids(self, said: Iterable[str]) -> list[UUID]:
        known = {_fold(c.row.name): uuid for uuid, c in self.channels.items()}
        wanted = [*dict.fromkeys(said)]
        missing = [name for name in wanted if _fold(name) not in known]
        if missing and not self.channels:
            raise Invalid("OUTLINE_UNKNOWN", t("outline.noChannels"))
        if missing:
            raise Invalid(
                "OUTLINE_UNKNOWN",
                t(
                    "outline.noChannel",
                    names=listed(missing),
                    choices=listed(c.row.name for c in self.channels.values()),
                ),
            )
        return [known[_fold(name)] for name in wanted]

    def channel_names(self, uuids: Iterable[UUID]) -> list[str]:
        return [self.channels[u].row.name for u in dict.fromkeys(uuids) if u in self.channels]

    async def objects(
        self, table: Table, by: Breakdown, said: Sequence[str], held: Sequence[Picked] = ()
    ) -> list[Picked]:
        wanted = [*dict.fromkeys(said)]
        found = _by_name(held)
        asked = [name for name in wanted if _fold(name) not in found]
        if asked:
            async with self._readings.open(self.source) as db:
                numbers = Numbers(db, self.catalog)
                day = await numbers.day(table)
                rows = await numbers.named(table, by, day, asked) if day else []
                found |= _by_name(rows)
                missing = next((name for name in asked if _fold(name) not in found), None)
                if missing is not None:
                    near = await numbers.choices(table, by, day, missing.strip()) if day else []
                    raise _unknown(by, missing, near)
        for name in wanted:
            if len(same := found[_fold(name)]) > 1:
                raise Invalid(
                    "OUTLINE_UNCLEAR",
                    t("outline.sameName", what=spoken(by.title), name=name, count=len(same)),
                )
        return [found[_fold(name)][0] for name in wanted]


def _by_name(rows: Sequence[Picked]) -> dict[str, list[Picked]]:
    found: dict[str, list[Picked]] = defaultdict(list)
    for row in rows:
        for name in {_fold(row.name or row.key), _fold(row.key)}:
            found[name].append(row)
    return found


def _unknown(by: Breakdown, name: str, near: Sequence[Picked]) -> Invalid:
    what = spoken(by.title)
    if not near:
        return Invalid("OUTLINE_UNKNOWN", t("outline.noObject", what=what, name=name))
    choices = listed(p.name for p in near[:_SIMILAR])
    return Invalid(
        "OUTLINE_UNKNOWN", t("outline.noObjectButNear", what=what, name=name, choices=choices)
    )
