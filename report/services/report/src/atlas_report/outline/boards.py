from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from typing import Any
from uuid import UUID

from atlas_base import listed, uuid7
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from ..access import Caller, Visibility
from ..dashboards import (
    BoardFilter,
    Chart,
    ChartDoc,
    Dashboard,
    DashboardDoc,
    FilterDoc,
    FilterKind,
    Status,
    time_range,
)
from ..datasets import DatasetDef, TimeGrain
from ..db.locks import one_at_a_time
from ..errors import Conflict, Invalid
from ..i18n import t
from ..naming import PRESETS
from ..query import Condition, StructuredQuery
from ..wiring import Report
from .charts import ChartWriter, chart_doc, chart_problem, width_of
from .filters import DEFAULT_RANGE, FilterWriter, linked, period, period_text
from .links import Links
from .names import Names, Vocabulary
from .samples import read
from .shapes import (
    ROWS,
    ChartNew,
    ChartOutlineOut,
    ChartTrialIn,
    DashboardEdit,
    DashboardNew,
    DashboardOutlineOut,
    DashboardPublishedOut,
    DashboardSavedOut,
    FilterIn,
    FilterOutlineOut,
    NotPublished,
    NotSaved,
    ProblemOut,
    SampleOut,
)
from .titles import Titled, told_apart
from .values import Values

__all__ = ["DashboardOutlines"]

_TRIAL_ROWS = 100


class DashboardOutlines:
    def __init__(self, rp: Report, session: AsyncSession, caller: Caller) -> None:
        self._rp = rp
        self._session = session
        self._caller = caller
        self._boards = rp.dashboards(session)
        self._query = rp.query(session)
        self._links = Links(rp.settings)
        self._names = Names(caller, self._boards, rp.access, self._links)
        self._values = Values(caller, self._query)

    async def read(self, said: str, *, data: bool) -> DashboardOutlineOut:
        d = await self._names.dashboard(said)
        return await self._shown(d, [c.chart_uuid for c in d.charts] if data else [])

    async def trial(self, given: ChartTrialIn) -> SampleOut:
        subject = given.model_dump(exclude={"range", "start", "end"}, exclude_unset=True)
        writer = await self._writer()
        doc = await writer.new(ChartNew.model_validate({**subject, "title": given.type}))
        known = await self._names.vocabularies([doc.query.dataset])
        conditions, said = await self._within(known[doc.query.dataset], given)
        out = await read(
            self._query, self._caller, doc.query, conditions, given.compare, rows=_TRIAL_ROWS
        )
        return {**out, "period": said} if said else out

    async def create(self, new: DashboardNew) -> DashboardSavedOut:
        writer = await self._writer()
        charts = await self._added(writer, new.charts)
        titled = Titled([(uuid, c.title) for uuid, c in charts.items()])
        titled.distinct(c.title for c in new.charts)
        doc = DashboardDoc(
            name=new.name,
            group=new.group or None,
            description=new.description or None,
            charts=[*charts.values()],
            filters=await self._filters([], new.filters, [], [*charts.values()], ()),
        )
        who = f"{self._caller.tenant_uuid}:{self._caller.operator_uid}"
        await one_at_a_time(self._session, f"report-outline:{who}:{new.name}")
        if held := await self._boards.repo.owned(self._caller, new.name):
            wanted = _told(doc)
            same = next((d for d in held if _told(_doc(d)) == wanted), None)
            if same is None:
                return await self._kept(held[0], "name_taken")
            shown = await self._shown(same, [c.chart_uuid for c in same.charts])
            return {**shown, "saved": True, "already": True}
        d = await self._boards.create(
            self._caller, new.name, group=new.group, description=new.description
        )
        await self._boards.save(
            self._caller, d.dashboard_uuid, doc, expected_version=d.row_version, minted=charts
        )
        await self._session.commit()
        return {**await self._shown(d, charts), "saved": True, "already": False}

    async def update(
        self, said: str, rev: int, edit: DashboardEdit, *, change_published: bool
    ) -> DashboardSavedOut:
        d = await self._names.dashboard(said)
        self._boards.must_edit(self._caller, d)
        if d.row_version != rev:
            return await self._kept(d, "changed")
        if d.status == Status.PUBLISHED.value and not change_published:
            return await self._kept(d, "is_published")
        before, uuid = _doc(d), d.dashboard_uuid
        after, touched = await self._edited(before, edit)
        if after != before:
            minted = touched - {c.chart_uuid for c in before.charts}
            try:
                await self._boards.save(
                    self._caller, uuid, after, expected_version=rev, minted=minted
                )
                await self._session.commit()
            except (Conflict, StaleDataError) as exc:
                return await self._kept(await self._latest(uuid, exc), "changed")
        return {**await self._shown(d, touched), "saved": True}

    async def publish(self, said: str, rev: int) -> DashboardPublishedOut:
        d = await self._names.dashboard(said)
        self._boards.must_edit(self._caller, d)
        shown, uuid = await self._shown(d), d.dashboard_uuid
        if d.status == Status.PUBLISHED.value:
            return {**shown, "published": True, "already": True}
        why: NotPublished | None = "changed" if d.row_version != rev else None
        if why is None and shown["problems"]:
            why = "has_problems"
        if why is not None:
            return {**shown, "published": False, "reason": why}
        try:
            await self._boards.publish(self._caller, uuid, True, expected_version=rev)
            await self._session.commit()
        except (Conflict, StaleDataError) as exc:
            latest = await self._shown(await self._latest(uuid, exc))
            return {**latest, "published": False, "reason": "changed"}
        return {**await self._shown(d), "published": True, "already": False}

    async def _kept(self, d: Dashboard, why: NotSaved) -> DashboardSavedOut:
        return {**await self._shown(d), "saved": False, "reason": why}

    async def _latest(self, uuid: UUID, exc: Exception) -> Dashboard:
        if isinstance(exc, Conflict) and exc.code != "VERSION_CONFLICT":
            raise exc
        await self._session.rollback()
        return await self._boards.get(self._caller, uuid)

    async def _writer(self) -> ChartWriter:
        return ChartWriter(self._names, self._values, (await self._rp.params.load()).row_limit)

    async def _within(self, v: Vocabulary, given: ChartTrialIn) -> tuple[list[Condition], str]:
        grain = v.defn.time_grain
        if v.time is None or grain is None:
            if given.range or given.start or given.end:
                raise Invalid("OUTLINE_UNCLEAR", t("outline.noTime", dataset=v.defn.name))
            return [], ""
        now = (await self._boards.moments.of([v.defn]))[v.defn.dataset_uuid]
        value = period(given, grain, now)
        if value is None:
            value = DEFAULT_RANGE[grain] if grain is TimeGrain.MINUTE else "all"
        found = time_range(grain, value, now)
        if found is None:
            return [], ""
        values = [at.isoformat() for at in found]
        within = Condition(field=v.time.code, op="range", values=[*values], source="board")
        return [within], period_text(value, grain)

    async def _added(self, writer: ChartWriter, new: Iterable[ChartNew]) -> dict[UUID, ChartDoc]:
        out: dict[UUID, ChartDoc] = {}
        # 逐个：数据集只读一次就记下来了；要查的是各图写的筛选值，每张图是不同的查询
        for one in new:
            uuid = uuid7()
            out[uuid] = (await writer.new(one)).model_copy(update={"chart_uuid": uuid})
        return out

    async def _edited(self, doc: DashboardDoc, e: DashboardEdit) -> tuple[DashboardDoc, set[UUID]]:
        writer = await self._writer()
        charts = {c.chart_uuid: c for c in doc.charts if c.chart_uuid is not None}
        titled = Titled([(uuid, c.title) for uuid, c in charts.items()])
        for gone in {titled.chart(said) for said in e.remove_charts}:
            del charts[gone]
        touched, moved = set[UUID](), set[UUID]()
        # 逐个：同一张图可以写两次，后一次接着前一次改；数据集只读一次就记下来了
        for one in e.charts:
            uuid = titled.chart(one.title)
            if (was := charts.get(uuid)) is None:
                raise Invalid("OUTLINE_UNCLEAR", t("outline.changeOrRemove", chart=one.title))
            charts[uuid] = await writer.edit(was, one)
            if not one.looks_only:
                touched.add(uuid)
            if charts[uuid].query.dataset != was.query.dataset:
                moved.add(uuid)
        added = await self._added(writer, e.add_charts)
        charts |= added
        titled = Titled([(uuid, c.title) for uuid, c in charts.items()])
        titled.distinct(
            [*(c.title for c in e.add_charts), *(c.new_title for c in e.charts if c.new_title)]
        )
        order = [titled.chart(said) for said in e.order] or [*charts]
        if len(order) != len(charts) or {*order} != {*charts}:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.orderAll", charts=listed(titled.names)))
        ordered = [charts[uuid] for uuid in order]
        new: dict[str, Any] = {
            key: value.strip() or None
            for key in ("group", "description")
            if (value := getattr(e, key)) is not None
        }
        if e.name is not None:
            new["name"] = e.name
        filters = await self._filters(doc.filters, e.filters, e.remove_filters, ordered, moved)
        after = doc.model_copy(update={**new, "charts": ordered, "filters": filters})
        return after, touched | {*added}

    async def _filters(
        self,
        held: Sequence[FilterDoc],
        given: Sequence[FilterIn],
        gone: Sequence[str],
        charts: Sequence[ChartDoc],
        moved: Collection[UUID],
    ) -> list[FilterDoc]:
        known = await self._names.vocabularies({c.query.dataset for c in charts})
        writer = FilterWriter(self._values, self._rp.now())
        kept = {f.filter_uuid or uuid7(): _unlinked(f, moved) for f in held}
        titled = Titled([(uuid, f.title) for uuid, f in kept.items()])
        for uuid in {titled.filter(said) for said in gone}:
            del kept[uuid]
        # 逐个：同名的筛选器后一个接着前一个改；要查的是各自写的筛选值
        for one in given:
            left = Titled([(uuid, f.title) for uuid, f in kept.items()])
            uuid = left.find(one.title) or uuid7()
            kept[uuid] = await writer.write(one, kept.get(uuid), charts, known)
        return [linked(f, charts, known) for f in kept.values()]

    async def _shown(self, d: Dashboard, sampled: Collection[UUID] = ()) -> DashboardOutlineOut:
        bounds = await self._boards.bind_board(d, {})
        defs = {defn.dataset_uuid: defn for _, defn in bounds if defn is not None}
        row_limit = (await self._rp.params.load()).row_limit
        titles = told_apart(PRESETS.shown(c.title, d.preset) for c in d.charts)
        await self._session.commit()
        owners = await self._rp.access.names(self._caller, [d.owner_uid])
        data = await self._rp.samples.of(
            self._caller,
            {
                c.chart_uuid: bound
                for c, (bound, defn) in zip(d.charts, bounds, strict=True)
                if c.chart_uuid in sampled and defn is not None
            },
        )
        known = {uuid: Vocabulary(defn) for uuid, defn in defs.items()}
        problems: list[ProblemOut] = [] if d.charts else [{"message": t("outline.noCharts")}]
        charts: list[ChartOutlineOut] = []
        for c, title, (bound, defn) in zip(d.charts, titles, bounds, strict=True):
            out = _chart(c, title, known.get(bound.query.dataset))
            if off := bound.skipped:
                out["filters_off"] = [{"filter": x["title"], "reason": x["reason"]} for x in off]
            if c.chart_uuid in data:
                out["data"] = data[c.chart_uuid]
            charts.append(out)
            wrong = chart_problem(defn, c.view["type"], bound.query, bound.conditions, row_limit)
            if wrong is not None:
                problems.append({"chart": title, "message": wrong})
        by_uuid = {str(c.chart_uuid): x for c, x in zip(d.charts, titles, strict=True)}
        return {
            "name": d.shown,
            "group": PRESETS.shown(d.group_name, d.preset),
            "description": PRESETS.shown(d.description, d.preset),
            "state": Status(d.status),
            "rev": d.row_version,
            "owner": owners.get(d.owner_uid) or d.owner_uid,
            "can_edit": d.editable_by(self._caller),
            "charts": charts,
            "filters": _filters_out(d, by_uuid, defs.values()),
            "private_datasets": [
                x.name for x in defs.values() if x.visibility is Visibility.PRIVATE
            ],
            "problems": problems,
            "link": self._links.dashboard(d.dashboard_uuid),
            "edit_link": self._links.editor(d.dashboard_uuid),
        }


def _doc(d: Dashboard) -> DashboardDoc:
    return DashboardDoc(
        name=d.name,
        description=d.description,
        group=d.group_name,
        style=dict(d.style or {}),
        charts=[chart_doc(c) for c in d.charts],
        filters=[
            FilterDoc(
                filter_uuid=f.filter_uuid,
                kind=FilterKind(f.kind).value,
                title=f.title,
                field_code=f.field_code,
                props=dict(f.props or {}),
                links=dict(f.links or {}),
            )
            for f in d.filters
        ],
    )


def _told(doc: DashboardDoc) -> dict[str, Any]:
    at = {str(c.chart_uuid): str(i) for i, c in enumerate(doc.charts)}
    told = doc.model_dump(mode="json")
    for chart in told["charts"]:
        del chart["chart_uuid"]
    for f in told["filters"]:
        del f["filter_uuid"]
        f["links"] = {at[k]: v for k, v in f["links"].items() if k in at}
    return told


def _unlinked(f: FilterDoc, moved: Collection[UUID]) -> FilterDoc:
    gone = {str(uuid) for uuid in moved}
    links = {k: v for k, v in f.links.items() if v is None or k not in gone}
    return f.model_copy(update={"links": links})


def _chart(c: Chart, title: str, v: Vocabulary | None) -> ChartOutlineOut:
    q, options = StructuredQuery.model_validate(c.query), c.view.get("options") or {}
    metrics = [v.metric_name(m) for m in q.metrics] if v is not None else []
    dims = [v.shown(d.field) if v is not None else d.field for d in q.dims]
    out: ChartOutlineOut = {
        "title": title,
        "type": c.view["type"],
        "dataset": v.defn.name if v is not None else t("dataset.deleted"),
        "metrics": metrics,
        "dims": dims,
        "width": width_of(c.width),
    }
    if grain := next((d.grain for d in q.dims if d.grain), None):
        out["grain"] = grain
    if q.filters:
        out["where"] = [
            {
                "field": v.shown(x.field) if v is not None else x.field,
                "values": x.values,
                "exclude": x.op == "not_in",
            }
            for x in q.filters
        ]
    if q.sort is not None:
        among, at = dims if q.sort.by[0] == "d" else metrics, int(q.sort.by[1:])
        if at < len(among):
            out["sort"] = {"by": among[at], "desc": q.sort.dir == "desc"}
    if q.limit < ROWS:
        out["limit"] = q.limit
    if q.top is not None:
        out["top"] = q.top
    if options.get("compare"):
        out["compare"] = options["compare"]
    if options.get("upBad"):
        out["up_is_bad"] = True
    if options.get("spark"):
        out["spark"] = True
    if options.get("stack"):
        out["stack"] = True
    return out


def _filters_out(
    d: Dashboard, titles: dict[str, str], defs: Iterable[DatasetDef]
) -> list[FilterOutlineOut]:
    labels = {f.code: f.label for defn in defs for f in defn.fields.values()}
    names = told_apart(PRESETS.shown(f.title, d.preset) for f in d.filters)
    return [_filter(f, name, titles, labels) for f, name in zip(d.filters, names, strict=True)]


def _filter(
    f: BoardFilter, name: str, titles: dict[str, str], labels: dict[str, str]
) -> FilterOutlineOut:
    props, kind = f.props or {}, FilterKind(f.kind)
    default = props.get("default")
    out: FilterOutlineOut = {"title": name, "kind": kind, "default": ""}
    if kind is FilterKind.TIME:
        grain = TimeGrain(props.get("grain") or TimeGrain.MONTH)
        out["grain"], out["default"] = grain, period_text(default, grain)
    else:
        code = f.field_code or ""
        out["field"] = labels.get(code, code)
        if chosen := default if isinstance(default, list) else [default] if default else []:
            out["default"] = listed(str(x) for x in chosen)
    if off := [titles[k] for k, v in (f.links or {}).items() if v is None and k in titles]:
        out["except_charts"] = off
    return out
