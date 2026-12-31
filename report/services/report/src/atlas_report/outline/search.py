from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller
from ..dashboards import DashboardFilter, DashboardRow, Status
from ..datasets import Dataset, DatasetDef, DatasetFilter, DataType, MetricDef, TimeGrain
from ..errors import Invalid
from ..i18n import t
from ..naming import PRESETS
from ..query import DimRef, QueryFailure, QueryValidator, Sort, StructuredQuery
from ..wiring import Report
from .filters import PRESETS_OF
from .links import Links
from .names import Names, Vocabulary
from .shapes import (
    DashboardFoundOut,
    DatasetFoundOut,
    DatasetOutlineOut,
    FoundOut,
    MetricOutlineOut,
    TimeOut,
)
from .values import Values

__all__ = ["OutlineSearch"]

_MOST = 20
_WORDS = 6
_NAMES = 30


class OutlineSearch:
    def __init__(self, rp: Report, session: AsyncSession, caller: Caller) -> None:
        self._rp = rp
        self._caller = caller
        self._boards = rp.dashboards(session)
        self._query = rp.query(session)
        self._links = Links(rp.settings)

    async def search(self, q: str) -> FoundOut:
        words = tuple(q.split()[:_WORDS])
        boards, all_boards = await self._boards.page(
            self._caller, DashboardFilter(words=words), newest=True, limit=_MOST
        )
        datasets, all_datasets = await self._boards.datasets.page(
            DatasetFilter(words=words, readable_by=self._caller), newest=True, limit=_MOST
        )
        owners = await self._rp.access.names(
            self._caller, [*{r.dashboard.owner_uid for r in boards}]
        )
        out: FoundOut = {
            "dashboards": [self._board(r, owners) for r in boards],
            "datasets": [_dataset(d) for d in datasets],
            "can_manage_datasets": self._caller.manager,
            "datasets_link": self._links.datasets(),
        }
        if all_boards > len(boards):
            out["more_dashboards"] = True
        if all_datasets > len(datasets):
            out["more_datasets"] = True
        return out

    def _board(self, row: DashboardRow, owners: dict[str, str]) -> DashboardFoundOut:
        d = row.dashboard
        return {
            "name": d.shown,
            "group": PRESETS.shown(d.group_name, d.preset),
            "state": Status(d.status),
            "owner": owners.get(d.owner_uid) or d.owner_uid,
            "can_edit": d.editable_by(self._caller),
            "charts": row.charts,
            "link": self._links.dashboard(d.dashboard_uuid),
        }

    async def dataset(self, said: str, field: str, q: str) -> DatasetOutlineOut:
        names = Names(self._caller, self._boards, self._rp.access, self._links)
        v = await names.dataset(said)
        row = await self._boards.datasets.get(v.defn.dataset_uuid)
        chosen = v.dim(field) if field else None
        labels = {code: f.label for code, f in v.defn.fields.items()}
        out: DatasetOutlineOut = {
            "name": v.defn.name,
            "about": PRESETS.shown(row.description, row.preset),
            "metrics": [_metric(m, labels) for m in v.metrics],
            "dims": [v.shown(f.code) for f in v.dims],
        }
        if (time := await self._time(v)) is not None:
            out["time"] = time
        if chosen is not None:
            values, more = await Values(self._caller, self._query).of(v, chosen, q)
            out["values"] = values
            if more:
                out["more_values"] = True
        elif q:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.searchNeedsField"))
        return out

    async def _time(self, v: Vocabulary) -> TimeOut | None:
        field, updated = v.time, v.defn.time_grain
        if field is None or updated is None:
            return None
        out: TimeOut = {
            "name": v.shown(field.code),
            "updated_by": updated,
            "grains": [*QueryValidator.allowed_grains(v.defn, field.code)],
            "ranges": [{"range": k, "name": x} for k, x in PRESETS_OF[updated].items()],
        }
        if updated is TimeGrain.MINUTE:
            return out
        newest = StructuredQuery(
            dataset=v.defn.dataset_uuid,
            dims=[DimRef(field=field.code, grain="day" if updated is TimeGrain.DAY else "month")],
            sort=Sort(by="d0", dir="desc"),
            limit=1,
        )
        try:
            result = await self._query.run(self._caller, newest)
        except QueryFailure as exc:
            out["why_not"] = exc.message
        else:
            latest = next((r[0] for r in result.rows), None)
            out["latest"] = None if latest is None else str(latest)
        return out


def _dataset(d: Dataset) -> DatasetFoundOut:
    v = Vocabulary(DatasetDef.of(d))
    return {
        "name": v.defn.name,
        "about": PRESETS.shown(d.description, d.preset),
        "metrics": [m.name for m in v.metrics[:_NAMES]],
        "dims": [v.shown(f.code) for f in v.dims[:_NAMES]],
    }


def _metric(m: MetricDef, labels: dict[str, str]) -> MetricOutlineOut:
    return {
        "name": m.name,
        "about": m.description,
        "formula": m.expr.display(labels) if m.expr is not None else "",
        "type": DataType(m.data_type),
        "unit": m.unit,
    }
