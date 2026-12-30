from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, datetime
from statistics import median_low
from uuid import UUID
from zoneinfo import ZoneInfo

from atlas_base import listed, said

from ...errors import Unavailable
from ...i18n import t
from ...settings import MonitoringSettings
from ..access import Member
from ..catalog import Found, spoken
from ..definition import RuleDef, Span, Threshold, condition_text
from ..figures import figure
from ..hours import allowed_from
from ..judging import Hit
from ..measuring import Point, Reading
from ..preview import Preview, Previewer
from ..query import READ_MAX, RECENT_DAYS
from .names import Names
from .shapes import BarOut, FiguresOut, HistoryOut, TrialOut, ValueOut, WouldRingOut

__all__ = ["Trials"]

_TOP = 5


class Trials:
    def __init__(
        self,
        previewer: Previewer,
        settings: MonitoringSettings,
        clock: Callable[[], datetime],
    ) -> None:
        self._previewer = previewer
        self._settings = settings
        self._clock = clock

    async def of(
        self,
        who: Member,
        names: Names,
        d: RuleDef,
        *,
        rule_uuid: UUID | None = None,
        bars: Sequence[Threshold] | None = None,
    ) -> TrialOut:
        try:
            seen = await self._previewer.of(
                who,
                d,
                rule_uuid=rule_uuid,
                chosen="",
                offset=0,
                limit=READ_MAX,
                last_month=d.span is Span.MONTH and bool(d.group),
            )
        except Unavailable as exc:
            return {"tried": False, "why_not": said(exc)}
        if seen.found is None or not seen.asked or seen.day is None:
            why = seen.problems[0].message if seen.day and seen.problems else t("outline.noData")
            return {"tried": False, "why_not": why}
        shown = _Shown(d, seen.found, seen)
        out: TrialOut = {
            "tried": True,
            "data_until": seen.day.isoformat(),
            "figures": shown.figures(),
            "bars": [
                shown.bar(b) for b in (d.levels if bars is None else bars) if b.value is not None
            ],
        }
        if seen.expected is not None and seen.day < seen.expected:
            out["late"] = seen.expected.isoformat()
        if rule_uuid is not None:
            out["would_ring"] = self._would_ring(names, shown, d, seen.rising)
            if (told := seen.told) is not None:
                out["notice"] = {"title": told.message.title, "body": told.message.body}
        if warnings := shown.warnings():
            out["warnings"] = warnings
        return out

    def _would_ring(
        self, names: Names, shown: _Shown, d: RuleDef, rising: Sequence[Hit]
    ) -> WouldRingOut:
        out: WouldRingOut = {
            "count": len(rising),
            "items": [shown.value(h.reading) for h in rising[:_TOP]],
            "channels": names.channel_names(c for h in rising for c in h.level.channels),
        }
        now = self._clock()
        if rising and (when := allowed_from(now, d.window, self._settings)) > now:
            local = when.astimezone(ZoneInfo(self._settings.timezone))
            out["tell_at"] = local.strftime("%Y-%m-%d %H:%M")
        return out


class _Shown:
    def __init__(self, d: RuleDef, found: Found, seen: Preview) -> None:
        self._d = d
        self._metric = found.metric
        self._seen = seen

    def _figure(self, value: float | None) -> str | None:
        metric = self._metric
        return None if value is None else figure(value, spoken(metric.unit), metric.digits)

    def value(self, reading: Reading) -> ValueOut:
        name = reading.name or listed(p.name or p.key for p in self._d.only)
        return {"name": name, "value": self._figure(reading.value)}

    def figures(self) -> FiguresOut:
        out: FiguresOut = {"history": self._history()}
        if self._d.group:
            out["objects"] = self._seen.count
            out["top"] = [self.value(x.reading) for x in self._seen.objects[:_TOP]]
        else:
            out["now"] = self._figure(self._seen.chosen.value if self._seen.chosen else None)
        return out

    def _history(self) -> HistoryOut:
        chosen, series = self._seen.chosen, self._seen.series
        if chosen is None or series is None:
            return {}
        out: HistoryOut = {"of": chosen.name} if self._d.group else {}
        if self._d.span is Span.MONTH:
            out["last_month"] = self._figure(series.previous[-1].value if series.previous else None)
            return out
        known = [(p.value, p.day) for p in series.current if p.value is not None]
        if known:
            highest, on = max(known, key=lambda x: x[0])
            out["usual"] = self._figure(median_low([v for v, _ in known])) or ""
            out["highest"], out["highest_on"] = self._figure(highest) or "", on.isoformat()
        return out

    def bar(self, bar: Threshold) -> BarOut:
        out: BarOut = {
            "condition": condition_text(bar, self._metric),
            "now": sum(bar.reached(x.reading.value) for x in self._seen.objects),
        }
        series = self._seen.series
        if self._d.span is Span.MONTH:
            if self._d.group:
                out["last_month"] = sum(bar.reached(r.value) for r in self._seen.last_month)
            if series is not None:
                out["this_month_on"] = _first(bar, series.current)
                out["last_month_on"] = _first(bar, series.previous)
        elif series is not None:
            recent = series.current[-RECENT_DAYS:]
            out["days_in_30"] = sum(bar.reached(p.value) for p in recent)
        return out

    def warnings(self) -> list[str]:
        out: list[str] = []
        if self._d.group and not self._seen.count:
            out.append(t("outline.noObjects"))
        gap = self._metric.gap
        if gap is not None and self._seen.gaps:
            out.append(
                t(
                    "outline.silent",
                    names=listed(self._seen.gaps),
                    count=self._seen.gap_count,
                    note=spoken(gap.note),
                )
            )
        return out


def _first(bar: Threshold, points: Sequence[Point]) -> str | None:
    on: date | None = next((p.day for p in points if bar.reached(p.value)), None)
    return on.isoformat() if on else None
