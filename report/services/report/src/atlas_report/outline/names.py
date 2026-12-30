from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from uuid import UUID

from atlas_base import LOCALES, listed, localize

from ..access import AccessControl, Caller
from ..dashboards import Dashboard, DashboardFilter, DashboardService
from ..datasets import (
    Dataset,
    DatasetDef,
    DatasetFilter,
    FieldDef,
    FieldKind,
    MetricDef,
)
from ..errors import Invalid, NotFound
from ..i18n import t
from .links import Links

__all__ = ["Names", "Vocabulary", "picked", "same_name"]

_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.IGNORECASE)
_CHOICES = 20


def _fold(said: str) -> str:
    return "".join(said.split()).casefold()


def _spoken(name: str) -> set[str]:
    return {_fold(localize(name, locale)) for locale in LOCALES}


def same_name(said: str, *names: str) -> bool:
    return any(_fold(said) in _spoken(name) for name in names)


def picked[T](said: str, options: Sequence[tuple[T, tuple[str, ...]]]) -> list[T]:
    exact = [one for one, names in options if said in names]
    return exact or [one for one, names in options if same_name(said, *names)]


class Vocabulary:
    def __init__(self, defn: DatasetDef) -> None:
        self.defn = defn
        self.usable = [
            f
            for f in defn.fields.values()
            if f.kind is not FieldKind.NUMBER and not f.hidden and f.code not in defn.missing
        ]
        self.dims = [f for f in self.usable if f.kind is FieldKind.DIMENSION]
        self.metrics = [
            m for m in defn.metrics.values() if m.expr and not defn.missing & {*m.expr.cols}
        ]
        self._labels = Counter(f.label for f in defn.fields.values())

    @property
    def time(self) -> FieldDef | None:
        return next((f for f in self.usable if f.code == self.defn.time_field), None)

    def shown(self, code: str) -> str:
        f = self.defn.fields.get(code)
        return f.label if f is not None and self._labels[f.label] == 1 else code

    def metric_name(self, metric: UUID) -> str:
        found = self.defn.metrics.get(metric)
        return found.name if found else str(metric)

    def field(self, said: str) -> FieldDef:
        return self._field(said, self.usable)

    def dim(self, said: str) -> FieldDef:
        return self._field(said, self.dims)

    def labelled(self, label: str) -> FieldDef | None:
        return next((f for f in self.dims if f.label == label), None)

    def _field(self, said: str, among: Sequence[FieldDef]) -> FieldDef:
        hits = picked(said, [(f, (f.code, f.label)) for f in among])
        if not hits:
            choices = listed(self.shown(f.code) for f in among)
            raise Invalid(
                "OUTLINE_UNKNOWN",
                t("outline.noField", dataset=self.defn.name, field=said, choices=choices),
            )
        if len(hits) > 1:
            choices = listed(f.code for f in hits)
            raise Invalid("OUTLINE_UNCLEAR", t("outline.sameField", field=said, choices=choices))
        return hits[0]

    def metric(self, said: str) -> MetricDef:
        hits = picked(said, [(m, (m.name,)) for m in self.metrics])
        if len(hits) != 1:
            choices = listed(m.name for m in self.metrics)
            raise Invalid(
                "OUTLINE_UNKNOWN",
                t("outline.noMetric", dataset=self.defn.name, metric=said, choices=choices),
            )
        return hits[0]


class Names:
    def __init__(
        self,
        caller: Caller,
        dashboards: DashboardService,
        access: AccessControl,
        links: Links,
    ) -> None:
        self._caller = caller
        self._datasets = dashboards.datasets
        self._dashboards = dashboards
        self._access = access
        self._links = links
        self._known: dict[UUID, Vocabulary] = {}

    async def dataset(self, said: str) -> Vocabulary:
        defn = await self._found(said.strip())
        await self._access.can_read(self._caller, defn.ref())
        return self._remember(defn)

    async def vocabularies(self, uuids: Iterable[UUID]) -> dict[UUID, Vocabulary]:
        wanted = {*uuids}
        missing = [u for u in wanted if u not in self._known]
        for defn in (await self._datasets.definitions(missing)).values():
            self._remember(defn)
        return {u: self._known[u] for u in wanted if u in self._known}

    def _remember(self, defn: DatasetDef) -> Vocabulary:
        return self._known.setdefault(defn.dataset_uuid, Vocabulary(defn))

    async def _found(self, said: str) -> DatasetDef:
        if held := next((v.defn for v in self._known.values() if v.defn.name == said), None):
            return held
        if given := _ID.findall(said):
            defn = await self._datasets.definition(UUID(given[-1]))
            if defn is not None:
                return defn
        elif exact := await self._datasets.repo.by_name(said):
            return DatasetDef.of(exact)
        near, _ = await self._datasets.page(DatasetFilter(q=said), limit=_CHOICES)
        hits = [d for d in near if same_name(said, d.shown)]
        if len(hits) == 1:
            return DatasetDef.of(hits[0])
        rows = near or (await self._any_datasets())
        choices = listed(d.shown for d in rows)
        if not rows:
            raise Invalid("OUTLINE_UNKNOWN", t("outline.noDatasets"))
        raise Invalid("OUTLINE_UNKNOWN", t("outline.noDataset", dataset=said, choices=choices))

    async def _any_datasets(self) -> list[Dataset]:
        rows, _ = await self._datasets.page(
            DatasetFilter(readable_by=self._caller), newest=True, limit=_CHOICES
        )
        return rows

    async def dashboard(self, said: str) -> Dashboard:
        said = said.strip()
        if given := _ID.findall(said):
            return await self._dashboards.get(self._caller, UUID(given[-1]))
        hits = await self._dashboards.repo.named(self._caller, said)
        near: list[Dashboard] = []
        if not hits:
            rows, _ = await self._dashboards.page(
                self._caller, DashboardFilter(q=said), newest=True, limit=_CHOICES
            )
            near = [r.dashboard for r in rows]
            hits = [d for d in near if same_name(said, d.shown)]
        if len(hits) == 1:
            return await self._dashboards.get(self._caller, hits[0].dashboard_uuid)
        if hits:
            links = listed(
                self._links.dashboard(d.dashboard_uuid) or str(d.dashboard_uuid) for d in hits
            )
            raise Invalid(
                "OUTLINE_UNCLEAR",
                t("outline.sameDashboard", name=said, count=len(hits), links=links),
            )
        if near:
            choices = listed(d.shown for d in near)
            raise NotFound(
                "DASHBOARD_NOT_FOUND",
                t("outline.noDashboardButNear", name=said, choices=choices),
            )
        raise NotFound("DASHBOARD_NOT_FOUND", t("outline.noDashboard", name=said))
