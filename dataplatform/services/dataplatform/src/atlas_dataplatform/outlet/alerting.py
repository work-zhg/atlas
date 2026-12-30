from __future__ import annotations

from typing import Any

from atlas_base import LOCALES, localize

from ..catalog import Topics
from ..i18n import t

__all__ = ["alert_catalog"]

_CATEGORIES = {"cost": t("alert.cost"), "calls": t("alert.calls")}
_METRICS = {
    "model_cost": (t("alert.modelCost"), t("alert.yuan")),
    "model_calls": (t("alert.modelCalls"), t("alert.times")),
    "model_failures": (t("alert.modelFailures"), "%"),
    "model_latency": (t("alert.modelLatency"), t("alert.seconds")),
    "model_tokens": (t("alert.modelTokens"), t("alert.tenThousand")),
}
_DIMENSIONS = {
    "model": t("alert.model"),
    "dept": t("alert.dept"),
    "user": t("alert.user"),
    "agent": t("alert.agent"),
}
_GAPS = {"model_cost": (t("alert.noPrice"), t("alert.setPrice"))}


def _wording(text: str) -> dict[str, str]:
    return {locale: localize(text, locale) for locale in LOCALES}


def _metric(key: str, mark: dict[str, Any]) -> dict[str, Any]:
    title, unit = _METRICS[key]
    out = {**mark, "key": key, "title": _wording(title), "unit": _wording(unit)}
    if "times" in mark:
        out["times"] = str(mark["times"])
    if "gap" in mark:
        note, link_text = _GAPS[key]
        out["gap"] = {**mark["gap"], "note": _wording(note), "link_text": _wording(link_text)}
    return out


def alert_catalog(topics: Topics, timezone: str) -> dict[str, Any]:
    deadlines = {topic.code: topic.deadline for topic in topics.topics}
    tables = [
        {
            "table": f.code,
            "date": f.date_column,
            "deadline": f"{deadlines[f.topic]:%H:%M}",
            "metrics": [_metric(k, m) for k, m in f.alerts.metrics.items()],
            "dimensions": [
                {"key": k, "title": _wording(_DIMENSIONS[k]), **d}
                for k, d in f.alerts.dimensions.items()
            ],
        }
        for f in topics.files
        if f.alerts and f.topic
    ]
    return {
        "timezone": timezone,
        "categories": [{"key": k, "title": _wording(v)} for k, v in _CATEGORIES.items()],
        "tables": tables,
    }
