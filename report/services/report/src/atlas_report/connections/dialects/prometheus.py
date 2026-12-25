"""Prometheus：用它的 HTTP 接口查指标，返回一组带标签的序列。

    instant   某一刻的值，每条序列一个数
    range     一段时间，隔 step 秒一个数

★ 只用查询接口（/api/v1/query、query_range、status/buildinfo），写不进去东西。
★ 直连检查过的 IP（atlas_netguard.pin）；Host 头、TLS 用的主机名还是填的那个。TLS 不校验证书，和别的
  库的「加密」是同一个意思（SslMode.REQUIRE）。
★ 写错的 PromQL 把它的原话带回去（BAD_QUERY）：写的人要看得到错在第几个字符。
"""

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

from ..model import ConnectionSpec, DbKind, SslMode
from .base import DbError, DbErrorKind, Driver, Probe

__all__ = ["PromSession", "PrometheusDriver", "Series"]

#: 一次最多收多少内容：几条线、几百个点只有几十 KB，超过它是条件没写好
MAX_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class Series:
    """一条序列：标签，和 (时间戳, 值)。算不出来的值（NaN、无穷）是 None。"""

    labels: dict[str, str]
    points: list[tuple[float, float | None]]


class _Fixed:
    """pin() 要的「解析」：地址已经检查过了，永远给那一个。"""

    def __init__(self, ip: str) -> None:
        self._ip = ipaddress.ip_address(ip)

    async def resolve(self, host: str, port: int | None = None) -> list[IPAddress]:
        return [self._ip]


def pinned_transport(ip: str) -> httpx.AsyncBaseTransport:
    """测试里换成假的 Prometheus。"""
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
            raise DbError(DbErrorKind.BAD_QUERY, "结果是一个数或一段时间，要是一组带标签的序列")
        return [
            Series(r["metric"], [(float(r["value"][0]), _number(r["value"][1]))])
            for r in data["result"]
            if "value" in r
        ]

    async def range(
        self, promql: str, *, start: int, end: int, step: int, timeout_s: float
    ) -> list[Series]:
        """从 start 到 end（含）每 step 秒一个点；没有数的点不在结果里。"""
        form = {"query": promql, "start": str(start), "end": str(end), "step": str(step)}
        data = await self._post("query_range", form, timeout_s)
        return [
            Series(r["metric"], [(float(t), _number(v)) for t, v in r["values"]])
            for r in data["result"]
            if "values" in r
        ]

    async def version(self) -> str:
        """托管的 Prometheus 不一定开放这个接口，问不到就只写名字。"""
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
                        raise DbError(DbErrorKind.TOO_LARGE, "返回的数据太多")
        except httpx.ConnectTimeout as exc:
            raise DbError(DbErrorKind.UNREACHABLE, "连不上：超时") from exc
        except httpx.TimeoutException as exc:
            raise DbError(DbErrorKind.TIMEOUT, "查询超时") from exc
        except httpx.HTTPError as exc:
            raise DbError(DbErrorKind.UNREACHABLE, f"连不上：{exc or type(exc).__name__}") from exc
        if r.status_code in (401, 403):
            raise DbError(DbErrorKind.AUTH_FAILED, "认证失败：账号或密码不对，或者没有查询权限")
        try:
            answer = json.loads(body)
            status = answer["status"]
        except (ValueError, KeyError, TypeError) as exc:
            raise DbError(
                DbErrorKind.FAILED, f"对方不是 Prometheus，或者它前面的代理报错（{r.status_code}）"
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
            return DbError(DbErrorKind.TIMEOUT, "查询超时")
        case _:
            return DbError(DbErrorKind.FAILED, message or "Prometheus 报错，没有说原因")


class _Pool:
    """httpx 自己管连接；同时查几条由取数槽位控制。"""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http
        self._session = PromSession(http)

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[PromSession]:
        yield self._session

    async def close(self) -> None:
        await self._http.aclose()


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
        # 先真的查一次：能查才算连上，版本接口可能没开放
        await session.instant("vector(1)", at=0, timeout_s=5)
        return Probe(await session.version())
