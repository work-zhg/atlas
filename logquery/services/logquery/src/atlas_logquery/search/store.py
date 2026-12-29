from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from atlas_servicekit import internal_client

from ..errors import Invalid, Unavailable
from ..i18n import t

__all__ = ["LogStore"]

logger = logging.getLogger(__name__)

_BUSY = (httpx.codes.TOO_MANY_REQUESTS, httpx.codes.SERVICE_UNAVAILABLE)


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
        response = await self._post("query", {"query": logsql})
        return [json.loads(line) for line in response.text.splitlines() if line.strip()]

    async def hits(self, logsql: str, *, start: str, end: str, step: str) -> list[dict[str, Any]]:
        form = {"query": logsql, "start": start, "end": end, "step": step, "field": "level"}
        found: list[dict[str, Any]] = (await self._post("hits", form)).json()["hits"]
        return found

    async def values(self, logsql: str, field: str) -> list[str]:
        form = {"query": logsql, "field": field, "limit": "200"}
        found = (await self._post("field_values", form)).json()["values"]
        return sorted(v["value"] for v in found if v["value"])

    async def _post(self, path: str, form: dict[str, str]) -> httpx.Response:
        form["timeout"] = f"{self._timeout_s}s"
        try:
            response = await self._http.post(f"/select/logsql/{path}", data=form)
        except httpx.HTTPError as exc:
            logger.warning("日志库连接失败：%r", exc)
            raise Unavailable("LOGS_UNREACHABLE", t("logs.unreachable")) from exc
        if response.status_code in _BUSY:
            logger.warning("日志库排队超时：%s", response.text[:200])
            raise Unavailable("LOGS_BUSY", t("logs.busy"))
        if response.is_server_error:
            logger.warning("日志库异常：HTTP %d %s", response.status_code, response.text[:200])
            raise Unavailable("LOGS_UNREACHABLE", t("logs.unreachable"))
        if response.is_error:
            raise Invalid("LOGS_REFUSED", t("logs.refused", response=response.text[:200]))
        return response
