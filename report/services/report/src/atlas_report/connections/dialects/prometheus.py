from __future__ import annotations

import ipaddress
import json
import math
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
from atlas_netguard import IPAddress, pin

from ...i18n import t
from ..model import ConnectionSpec, DbKind, SslMode
from .base import DbError, DbErrorKind, Driver, Probe

__all__ = ["PromSession", "PrometheusDriver", "Series"]

MAX_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class Series:
    labels: dict[str, str]
    points: list[tuple[float, float | None]]


class _Fixed:
    def __init__(self, ip: str) -> None:
        self._ip = ipaddress.ip_address(ip)

    async def resolve(self, host: str, port: int | None = None) -> list[IPAddress]:
        return [self._ip]


def pinned_transport(ip: str) -> httpx.AsyncBaseTransport:
    return pin(httpx.AsyncHTTPTransport(verify=False), _Fixed(ip))


def _number(raw: Any) -> float | None:
    v = float(raw)
    return v if math.isfinite(v) else None


class PromSession:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def instant(self, promql: str, *, at: float, timeout_s: float) -> list[Series]:
        data = await self._post("query", {"query": promql, "time": str(at)}, timeout_s)
        if data.get("resultType") != "vector":
            raise DbError(DbErrorKind.BAD_QUERY, t("db.needSeries"))
        return [
            Series(r["metric"], [(float(r["value"][0]), _number(r["value"][1]))])
            for r in data["result"]
            if "value" in r
        ]

    async def range(
        self, promql: str, *, start: int, end: int, step: int, timeout_s: float
    ) -> list[Series]:
        form = {"query": promql, "start": str(start), "end": str(end), "step": str(step)}
        data = await self._post("query_range", form, timeout_s)
        return [
            Series(r["metric"], [(float(t), _number(v)) for t, v in r["values"]])
            for r in data["result"]
            if "values" in r
        ]

    async def metrics(self) -> dict[str, tuple[str, str]]:
        data = await self._send("GET", "metadata", None, None)
        return {
            str(name): (str(found[0].get("type") or ""), str(found[0].get("help") or ""))
            for name, found in data.items()
            if found
        }

    async def aclose(self) -> None:
        await self._http.aclose()

    async def version(self) -> str:
        try:
            info = await self._send("GET", "status/buildinfo", None, None)
        except DbError as exc:
            if exc.kind is DbErrorKind.AUTH_FAILED:
                raise
            return "Prometheus"
        return f"Prometheus {info.get('version') or ''}".strip()

    async def _post(self, path: str, form: dict[str, str], timeout_s: float) -> dict[str, Any]:
        return await self._send("POST", path, {**form, "timeout": f"{timeout_s:g}s"}, timeout_s + 2)

    async def _send(
        self, method: str, path: str, form: dict[str, str] | None, timeout: float | None
    ) -> dict[str, Any]:
        options: dict[str, Any] = {} if timeout is None else {"timeout": timeout}
        body = bytearray()
        try:
            async with self._http.stream(method, f"/api/v1/{path}", data=form, **options) as r:
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise DbError(DbErrorKind.TOO_LARGE, t("db.tooMuch"))
        except httpx.ConnectTimeout as exc:
            raise DbError(DbErrorKind.UNREACHABLE, t("db.connectTimeout")) from exc
        except httpx.TimeoutException as exc:
            raise DbError(DbErrorKind.TIMEOUT, t("db.queryTimeout")) from exc
        except httpx.HTTPError as exc:
            raise DbError(
                DbErrorKind.UNREACHABLE, t("db.connectError", exc=exc or type(exc).__name__)
            ) from exc
        if r.status_code in (401, 403):
            raise DbError(DbErrorKind.AUTH_FAILED, t("db.authFailed"))
        try:
            answer = json.loads(body)
            status = answer["status"]
        except (ValueError, KeyError, TypeError) as exc:
            raise DbError(
                DbErrorKind.FAILED, t("db.notPrometheus", status_code=r.status_code)
            ) from exc
        if status == "success":
            return answer["data"]
        raise _translate(answer)


def _translate(answer: dict[str, Any]) -> DbError:
    message = str(answer.get("error") or "").removeprefix('invalid parameter "query": ')
    match answer.get("errorType"):
        case "bad_data" | "execution":
            return DbError(DbErrorKind.BAD_QUERY, message)
        case "timeout" | "canceled":
            return DbError(DbErrorKind.TIMEOUT, t("db.queryTimeout"))
        case _:
            return DbError(DbErrorKind.FAILED, message or t("db.prometheusUnknown"))


class _Pool:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._session = PromSession(http)

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[PromSession]:
        yield self._session

    async def close(self) -> None:
        await self._session.aclose()


class PrometheusDriver(Driver[PromSession]):
    kind = DbKind.PROMETHEUS

    def _client(
        self, ip: str, spec: ConnectionSpec, password: str, timeout: float
    ) -> httpx.AsyncClient:
        scheme = "https" if spec.ssl_mode is SslMode.REQUIRE else "http"
        host = f"[{spec.host}]" if ":" in spec.host else spec.host
        return httpx.AsyncClient(
            base_url=f"{scheme}://{host}:{spec.port}",
            auth=(spec.account, password) if spec.account else None,
            timeout=timeout,
            transport=pinned_transport(ip),
            trust_env=False,
        )

    async def connect(
        self, ip: str, spec: ConnectionSpec, password: str, *, timeout: float
    ) -> AbstractAsyncContextManager[PromSession]:
        @asynccontextmanager
        async def opened() -> AsyncIterator[PromSession]:
            async with self._client(ip, spec, password, timeout) as http:
                yield PromSession(http)

        return opened()

    async def open_pool(
        self, ip: str, spec: ConnectionSpec, password: str, *, max_size: int, timeout: float
    ) -> _Pool:
        return _Pool(self._client(ip, spec, password, timeout))

    async def probe(self, session: PromSession, spec: ConnectionSpec) -> Probe:
        await session.instant("vector(1)", at=0, timeout_s=5)
        return Probe(await session.version())
