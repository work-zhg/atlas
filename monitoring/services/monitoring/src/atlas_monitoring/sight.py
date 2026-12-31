from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Protocol

from atlas_dataviews import ViewRights
from sqlalchemy import ColumnElement, and_, or_, select, union
from sqlalchemy.orm import Mapped

from .access import Member
from .db.session import Sessions
from .rules import Engine
from .rules.model import split_views

__all__ = ["Sight", "SightReader", "ViewTitles"]


class _Seen(Protocol):
    @property
    def engine(self) -> str: ...

    @property
    def views(self) -> str: ...


@dataclass(frozen=True)
class Sight:
    promql: bool
    views: frozenset[str]

    def where(self, engine: Mapped[str], views: Mapped[str]) -> ColumnElement[bool]:
        mine = and_(engine == Engine.SQL.value, views.in_(self.views))
        return or_(mine, engine == Engine.PROMQL.value) if self.promql else mine

    def sees(self, row: _Seen) -> bool:
        if row.engine == Engine.PROMQL.value:
            return self.promql
        return row.views in self.views


@dataclass(frozen=True)
class ViewTitles:
    known: Mapping[str, str]

    def of(self, views: str) -> list[str]:
        return [self.known.get(n, n) for n in sorted(split_views(views))]


class SightReader:
    def __init__(
        self, sessions: Sessions, rights: ViewRights, *, used_by: Collection[Mapped[str]]
    ) -> None:
        self._sessions = sessions
        self._rights = rights
        self._used_by = used_by

    async def of(self, who: Member) -> Sight:
        async with self._sessions() as s:
            used = set(await s.scalars(union(*(select(views) for views in self._used_by))))
        split = {text: split_views(text) for text in used}
        named = {n for names in split.values() for n in names}
        readable = await self._rights.readable(who.asker, named)
        return Sight(
            who.platform, frozenset(text for text, names in split.items() if names <= readable)
        )

    async def titles(self) -> ViewTitles:
        return ViewTitles(await self._rights.titles())
