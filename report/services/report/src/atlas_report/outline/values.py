from __future__ import annotations

from collections.abc import Sequence

from atlas_base import listed

from ..access import Caller
from ..datasets import FieldDef
from ..errors import Invalid
from ..i18n import t
from ..query import Condition, DimRef, QueryFailure, QueryService, Scalar, StructuredQuery
from .names import Vocabulary

__all__ = ["Values"]

_MOST = 200
_SIMILAR = 10


class Values:
    def __init__(self, caller: Caller, query: QueryService) -> None:
        self._caller = caller
        self._query = query

    async def of(self, v: Vocabulary, f: FieldDef, q: str = "") -> tuple[list[Scalar], bool]:
        rows, more = await self._read(
            v, f, StructuredQuery(dataset=v.defn.dataset_uuid, limit=_MOST)
        )
        needle = q.strip().casefold()
        return [x for x in rows if needle in str(x).casefold()], more

    async def named(self, v: Vocabulary, f: FieldDef, said: Sequence[str]) -> list[Scalar]:
        wanted = [*dict.fromkeys(x for x in said if x)]
        if not wanted:
            return []
        rows, more = await self.of(v, f)
        found = _matched(wanted, rows)
        if more and (rest := [x for x in wanted if x not in found]):
            only = Condition(field=f.code, values=[*rest])
            asked = StructuredQuery(dataset=v.defn.dataset_uuid, filters=[only], limit=len(rest))
            found |= _matched(rest, (await self._read(v, f, asked))[0])
        if missing := [x for x in wanted if x not in found]:
            near = [x for x in rows if missing[0].casefold() in str(x).casefold()]
            raise Invalid(
                "OUTLINE_UNKNOWN",
                t(
                    "outline.noValue",
                    field=v.shown(f.code),
                    values=listed(missing),
                    choices=listed(str(x) for x in (near or rows)[:_SIMILAR]),
                ),
            )
        return [found[x] for x in wanted]

    async def _read(
        self, v: Vocabulary, f: FieldDef, q: StructuredQuery
    ) -> tuple[list[Scalar], bool]:
        try:
            result = await self._query.run(
                self._caller, q.model_copy(update={"dims": [DimRef(field=f.code)]})
            )
        except QueryFailure as exc:
            raise Invalid(
                "OUTLINE_VALUES_UNREAD",
                t("outline.valuesUnread", field=v.shown(f.code), why=exc.message),
            ) from exc
        return [r[0] for r in result.rows if r and r[0] is not None], result.truncated


def _matched(wanted: Sequence[str], rows: Sequence[Scalar]) -> dict[str, Scalar]:
    exact = {str(x): x for x in rows}
    folded = {str(x).casefold(): x for x in rows}
    return {
        x: exact[x] if x in exact else folded[x.casefold()]
        for x in wanted
        if x in exact or x.casefold() in folded
    }
