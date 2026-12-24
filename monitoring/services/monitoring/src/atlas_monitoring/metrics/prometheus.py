"""问 Prometheus：试运行一句 PromQL、重算过去几天、现在在算哪几条规则。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from atlas_servicekit import internal_client

from ..errors import Invalid, Unavailable

__all__ = ["PrometheusClient", "RuleGroup", "Sample"]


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
            raise Invalid("PROMQL_REFUSED", "要返回一组时间序列，不能是单个数字、一段区间或文字")
        return [Sample(_labels(r["metric"]), float(r["value"][1])) for r in data["result"]]

    async def matrix(
        self, query: str, *, start: datetime, end: datetime, step_s: int
    ) -> list[tuple[dict[str, str], list[float]]]:
        """每条时间序列 → 有数的那些时刻（Unix 秒）。"""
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
            (_labels(r["metric"]), [float(at) for at, _ in r["values"]]) for r in data["result"]
        ]

    async def rule_groups(self) -> list[RuleGroup]:
        data = await self._get("rules", {})
        return [RuleGroup(g["name"], g["file"], g["rules"]) for g in data["groups"]]

    async def _get(self, path: str, params: Mapping[str, str]) -> dict[str, Any]:
        try:
            response = await self._http.get(f"/api/v1/{path}", params=params)
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            reason = type(exc).__name__
            raise Unavailable("PROMETHEUS_UNREACHABLE", f"Prometheus 连不上（{reason}）") from exc
        if body.get("status") != "success":
            message = str(body.get("error") or f"HTTP {response.status_code}")
            if response.status_code in (400, 422):
                raise Invalid("PROMQL_REFUSED", f"Prometheus 不接受：{message}")
            raise Unavailable("PROMETHEUS_UNREACHABLE", f"Prometheus 出错：{message}")
        data: dict[str, Any] = body["data"]
        return data


def _labels(metric: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in metric.items() if k != "__name__"}
