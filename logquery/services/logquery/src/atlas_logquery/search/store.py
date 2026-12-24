"""LogStore：VictoriaLogs 的 HTTP 接口。"""

from __future__ import annotations

import json
from typing import Any

import httpx
from atlas_servicekit import internal_client

from ..errors import Invalid, Unavailable

__all__ = ["LogStore"]


class LogStore:
    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: int,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout_s = timeout_s
        self._http = internal_client("logs", base_url, timeout=timeout_s + 3, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def query(self, logsql: str) -> list[dict[str, str]]:
        """一行日志是一个对象，字段的值都是字符串。"""
        response = await self._post("query", {"query": logsql})
        return [json.loads(line) for line in response.text.splitlines() if line.strip()]

    async def hits(self, logsql: str, *, start: str, end: str, step: str) -> list[dict[str, Any]]:
        """每一段时间有多少行，按级别分开。"""
        form = {"query": logsql, "start": start, "end": end, "step": step, "field": "level"}
        found: list[dict[str, Any]] = (await self._post("hits", form)).json()["hits"]
        return found

    async def values(self, logsql: str, field: str) -> list[str]:
        """这些日志里，一个字段有哪些取值。"""
        form = {"query": logsql, "field": field, "limit": "200"}
        found = (await self._post("field_values", form)).json()["values"]
        return sorted(v["value"] for v in found if v["value"])

    async def _post(self, path: str, form: dict[str, str]) -> httpx.Response:
        form["timeout"] = f"{self._timeout_s}s"
        try:
            response = await self._http.post(f"/select/logsql/{path}", data=form)
        except httpx.HTTPError as exc:
            reason = type(exc).__name__
            raise Unavailable("LOGS_UNREACHABLE", f"日志库连不上（{reason}）") from exc
        if response.is_server_error:
            raise Unavailable("LOGS_UNREACHABLE", f"日志库出错：HTTP {response.status_code}")
        if response.is_error:
            raise Invalid("LOGS_REFUSED", f"日志库不接受这次查询：{response.text[:200]}")
        return response
