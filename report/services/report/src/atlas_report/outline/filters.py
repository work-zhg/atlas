from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import listed

from ..dashboards import (
    DAY_PRESETS,
    MINUTE_PRESETS,
    MONTH_PRESETS,
    ChartDoc,
    FilterDoc,
    FilterKind,
    time_range,
)
from ..datasets import FieldDef, TimeGrain
from ..errors import Invalid
from ..i18n import t
from .names import Vocabulary
from .shapes import FilterIn, Period
from .titles import Titled
from .values import Values

__all__ = ["DEFAULT_RANGE", "PRESETS_OF", "FilterWriter", "period", "period_text"]

PRESETS_OF: Mapping[TimeGrain, Mapping[str, str]] = {
    TimeGrain.MONTH: MONTH_PRESETS,
    TimeGrain.DAY: DAY_PRESETS,
    TimeGrain.MINUTE: MINUTE_PRESETS,
}
DEFAULT_RANGE = {TimeGrain.MONTH: "ytd", TimeGrain.DAY: "l14", TimeGrain.MINUTE: "1h"}
_DIGITS = {TimeGrain.MONTH: 7, TimeGrain.DAY: 10, TimeGrain.MINUTE: 16}


def period(given: Period, grain: TimeGrain, now: datetime) -> Any:
    if given.range:
        if given.start or given.end:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.rangeOrDates"))
        presets = PRESETS_OF[grain]
        if given.range not in presets:
            raise Invalid(
                "OUTLINE_UNKNOWN",
                t("outline.noRange", range=given.range, choices=listed(presets)),
            )
        return given.range
    if not given.start and not given.end:
        return None
    digits = _DIGITS[grain]
    if grain is TimeGrain.MINUTE and any(
        len(x) not in (0, digits) for x in (given.start, given.end)
    ):
        raise Invalid("OUTLINE_UNCLEAR", t("outline.badDates"))
    if grain is TimeGrain.DAY and any(len(x) == 7 for x in (given.start, given.end)):
        raise Invalid("OUTLINE_UNCLEAR", t("outline.badDates"))
    value = {key: said[:digits] for key, said in (("from", given.start), ("to", given.end)) if said}
    try:
        span = time_range(grain, value, now)
    except ValueError as exc:
        raise Invalid("OUTLINE_UNCLEAR", t("outline.badDates")) from exc
    if span is None or span[0] >= span[1]:
        raise Invalid("OUTLINE_UNCLEAR", t("outline.badDates"))
    return value


def period_text(value: Any, grain: TimeGrain) -> str:
    if isinstance(value, Mapping):
        return f"{value.get('from') or '…'} ~ {value.get('to') or '…'}"
    return PRESETS_OF[grain].get(str(value), "")


@dataclass(frozen=True)
class _Placed:
    chart_uuid: UUID
    title: str
    vocabulary: Vocabulary


class FilterWriter:
    def __init__(self, values: Values, now: datetime) -> None:
        self._values = values
        self._now = now

    async def write(
        self,
        f: FilterIn,
        was: FilterDoc | None,
        charts: Sequence[ChartDoc],
        known: Mapping[UUID, Vocabulary],
    ) -> FilterDoc:
        if was is not None and was.kind != f.kind.value:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.filterKindFixed", filter=f.title))
        placed = _placed(charts, known)
        props = dict(was.props) if was is not None else {}
        code: str | None = None
        if f.kind is FilterKind.TIME:
            grain = f.grain or _grain_of(props) or _shared_grain(f.title, placed)
            value = period(f, grain, self._now)
            if value is None:
                held = props.get("default") if _grain_of(props) is grain else None
                value = held or DEFAULT_RANGE[grain]
            if _grain_of(props) is not grain:
                props.pop("presets", None)
            offered = props.get("presets")
            if offered and isinstance(value, str) and value not in offered:
                props["presets"] = [*offered, value]
            props |= {"grain": grain.value, "default": value}
        else:
            code, props = await self._dimension(f, was, props, placed)
        doc = FilterDoc(
            filter_uuid=was.filter_uuid if was is not None else None,
            kind=f.kind.value,
            title=was.title if was is not None else f.title,
            field_code=code,
            props=props,
            links=dict(was.links) if was is not None and code == was.field_code else {},
        )
        if f.except_charts is not None:
            doc = _except(doc, f.except_charts, charts)
        return linked(doc, charts, known)

    async def _dimension(
        self, f: FilterIn, was: FilterDoc | None, props: dict[str, Any], placed: Sequence[_Placed]
    ) -> tuple[str, dict[str, Any]]:
        if not f.field and was is None:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.filterNeedsField", filter=f.title))
        found = _anywhere(f.field, placed) if f.field else None
        code = found[1].code if found is not None else (was.field_code if was is not None else "")
        assert code
        given = f.model_fields_set
        if was is None or "single" in given:
            props |= {"mode": "single" if f.single else "multi", "allow_all": True}
        if was is None or "values" in given or code != was.field_code:
            values: list[Any] = []
            if f.values:
                v, field = found or _anywhere(code, placed)
                values = await self._values.named(v, field, f.values)
            if code != (was.field_code if was is not None else code):
                props.pop("options", None)
            if offered := props.get("options"):
                props["options"] = [*dict.fromkeys([*offered, *values])]
            props |= {"default": values}
        return code, props


def linked(
    doc: FilterDoc, charts: Iterable[ChartDoc], known: Mapping[UUID, Vocabulary]
) -> FilterDoc:
    if doc.kind != FilterKind.DIMENSION.value or doc.field_code is None:
        return doc
    placed = _placed(charts, known)
    label = next(
        (
            p.vocabulary.defn.fields[doc.field_code].label
            for p in placed
            if doc.field_code in p.vocabulary.defn.fields
        ),
        None,
    )
    links = dict(doc.links)
    for p in placed:
        key = str(p.chart_uuid)
        if key in links or doc.field_code in p.vocabulary.defn.fields or label is None:
            continue
        same = p.vocabulary.labelled(label)
        if same is not None:
            links[key] = same.code
    return doc.model_copy(update={"links": links})


def _placed(charts: Iterable[ChartDoc], known: Mapping[UUID, Vocabulary]) -> list[_Placed]:
    return [
        _Placed(c.chart_uuid, c.title, known[c.query.dataset])
        for c in charts
        if c.chart_uuid is not None and c.query.dataset in known
    ]


def _anywhere(said: str, placed: Sequence[_Placed]) -> tuple[Vocabulary, FieldDef]:
    problem: Invalid | None = None
    for v in {id(p.vocabulary): p.vocabulary for p in placed}.values():
        try:
            return v, v.dim(said)
        except Invalid as exc:
            problem = problem or exc
    raise problem or Invalid("OUTLINE_UNCLEAR", t("outline.filterNeedsCharts"))


def _grain_of(props: Mapping[str, Any]) -> TimeGrain | None:
    return TimeGrain(props["grain"]) if props.get("grain") else None


def _shared_grain(title: str, placed: Sequence[_Placed]) -> TimeGrain:
    grains = {g for p in placed if (g := p.vocabulary.defn.time_grain) is not None}
    if len(grains) == 1:
        return grains.pop()
    if not grains:
        raise Invalid("OUTLINE_UNCLEAR", t("outline.noTimeAnywhere", filter=title))
    raise Invalid(
        "OUTLINE_UNCLEAR",
        t("outline.chooseGrain", filter=title, choices=listed(sorted(grains))),
    )


def _except(doc: FilterDoc, titles: Sequence[str], charts: Sequence[ChartDoc]) -> FilterDoc:
    titled = Titled([(c.chart_uuid, c.title) for c in charts if c.chart_uuid is not None])
    skipped = {str(titled.chart(title)) for title in titles}
    kept = {k: x for k, x in doc.links.items() if x is not None and k not in skipped}
    return doc.model_copy(update={"links": {**kept, **dict.fromkeys(skipped)}})
