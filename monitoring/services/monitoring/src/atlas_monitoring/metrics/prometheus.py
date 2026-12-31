from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx
from atlas_servicekit import internal_client

from ..errors import Invalid, Unavailable
from ..i18n import t

__all__ = ["PrometheusClient", "RuleGroup", "Sample"]

logger = logging.getLogger(__name__)

WARM_UP = timedelta(minutes=5)


@dataclass(frozen=True)
class Sample:
    labels: dict[str, str]
    value: float


@dataclass(frozen=True)
class RuleGroup:
    name: str
    file: str
    rules: list[dict[str, Any]]


class PrometheusClient:
    def __init__(
        self, base_url: str, *, timeout: float, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._timeout = timeout
        self._http = internal_client(
            "prometheus", base_url, timeout=timeout + 2, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def instant(self, query: str) -> list[Sample]:
        data = await self._get("query", {"query": query, "timeout": f"{self._timeout:g}s"})
        if data["resultType"] != "vector":
            raise Invalid("PROMQL_REFUSED", t("promql.instantOnly"))
        return [Sample(_labels(r["metric"]), float(r["value"][1])) for r in data["result"]]

    async def sampled(self, query: str) -> tuple[list[Sample], int]:
        started = time.perf_counter()
        samples = await self.instant(query)
        return samples, round((time.perf_counter() - started) * 1000)

    async def matrix(
        self, query: str, *, start: datetime, end: datetime, step_s: int
    ) -> list[tuple[dict[str, str], list[tuple[float, float]]]]:
        data = await self._get(
            "query_range",
            {
                "query": query,
                "start": str(start.timestamp()),
                "end": str(end.timestamp()),
                "step": str(step_s),
                "timeout": f"{self._timeout:g}s",
            },
        )
        return [
            (_labels(r["metric"]), [(float(at), float(v)) for at, v in r["values"]])
            for r in data["result"]
        ]

    async def metrics(self) -> dict[str, tuple[str, str]]:
        data = await self._get("metadata", {})
        return {
            str(name): (str(found[0].get("type") or ""), str(found[0].get("help") or ""))
            for name, found in data.items()
            if found
        }

    async def rule_groups(self) -> list[RuleGroup]:
        data = await self._get("rules", {})
        return [RuleGroup(g["name"], g["file"], g["rules"]) for g in data["groups"]]

    async def warmed_up(self, now: datetime) -> bool:
        data = await self._get("status/runtimeinfo", {})
        return now - datetime.fromisoformat(data["startTime"]) >= WARM_UP

    async def active_alerts(self) -> list[dict[str, str]]:
        data = await self._get("alerts", {})
        return [{str(k): str(v) for k, v in a["labels"].items()} for a in data["alerts"]]

    async def _get(self, path: str, params: Mapping[str, str]) -> dict[str, Any]:
        try:
            response = await self._http.get(f"/api/v1/{path}", params=params)
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Prometheus 连接失败：%r", exc)
            raise Unavailable("PROMETHEUS_UNREACHABLE", t("promql.unavailable")) from exc
        if body.get("status") != "success":
            message = str(body.get("error") or f"HTTP {response.status_code}")
            if response.status_code in (400, 422):
                raise Invalid("PROMQL_REFUSED", t("promql.refused", message=message))
            raise Unavailable("PROMETHEUS_UNREACHABLE", t("promql.broken", message=message))
        data: dict[str, Any] = body["data"]
        return data


def _labels(metric: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in metric.items() if k != "__name__"}
