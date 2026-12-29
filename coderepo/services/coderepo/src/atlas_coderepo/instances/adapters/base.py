from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
from atlas_netguard import AddressBlocked, AddressUnresolvable

from ...errors import Conflict, InstanceFailed, Invalid, NotFound, NotSupported
from ...i18n import t
from ..host import InviteState
from ..kinds import Capability, HostKind
from ..model import Health

__all__ = ["HealthReport", "HttpHost"]

logger = logging.getLogger(__name__)

HealthReport = Callable[[Health, str | None], Awaitable[None]]


async def _ignore(_: Health, __: str | None) -> None:
    return None


class HttpHost:
    kind: HostKind

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        api_url: str,
        health: Health = Health.OK,
        on_health: HealthReport | None = None,
        max_pages: int = 100,
    ) -> None:
        self._http = http
        self.api_url = api_url.rstrip("/")
        self._health = health
        self._on_health = on_health or _ignore
        self.max_pages = max_pages

    async def _auth_headers(self) -> dict[str, str]:
        raise NotImplementedError

    def _rate_limited(self, r: httpx.Response) -> bool:
        return r.status_code == 429

    def _url(self, path: str) -> str:
        return path if path.startswith("http") else f"{self.api_url}{path}"

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        content: AsyncIterator[bytes] | None = None,
        headers: dict[str, str] | None = None,
        forbidden_is_token: bool = True,
        auth: dict[str, str] | None = None,
        stream: bool = False,
        timeout: httpx.Timeout | None = None,
    ) -> httpx.Response:
        title = self.kind.label
        built = self._http.build_request(
            method,
            self._url(path),
            params={k: v for k, v in (params or {}).items() if v is not None},
            json=json,
            content=content,
            timeout=timeout or self._http.timeout,
            headers={
                **(auth if auth is not None else await self._auth_headers()),
                **(headers or {}),
            },
        )
        try:
            r = await self._http.send(built, stream=stream)
            if stream and r.status_code >= 400:
                await r.aread()
        except AddressBlocked as exc:
            logger.warning("%s 的地址不许连：%s", title, exc)
            await self._report(Health.UNREACHABLE, t("host.internalAddressShort"))
            raise Invalid(
                "ADDRESS_BLOCKED",
                t("host.internalAddress"),
            ) from exc
        except (httpx.HTTPError, AddressUnresolvable) as exc:
            logger.warning("%s 连不上：%r", title, exc)
            reason = _why(exc)
            await self._report(Health.UNREACHABLE, reason)
            raise InstanceFailed(
                "INSTANCE_UNREACHABLE", t("host.unreachable", title=title, reason=reason)
            ) from exc
        if self._rate_limited(r):
            raise InstanceFailed("INSTANCE_RATE_LIMITED", t("host.rateLimited", title=title))
        if r.status_code >= 500:
            reason = t("host.returned", title=title, status=r.status_code)
            await self._report(Health.UNREACHABLE, reason)
            raise InstanceFailed("INSTANCE_UNREACHABLE", t("host.tryLater", reason=reason))
        if r.status_code == 401 or (r.status_code == 403 and forbidden_is_token):
            reason = f"{r.status_code}: {error_text(r)}"[:300]
            await self._report(Health.UNAUTHORIZED, reason)
            raise InstanceFailed(
                "INSTANCE_UNAUTHORIZED",
                t("host.tokenRejected", title=title, reason=reason),
            )
        if r.has_redirect_location:
            raise NotFound("NOT_FOUND_ON_INSTANCE", t("host.moved", title=title))
        if r.status_code < 400:
            await self._report(Health.OK, None)
        return r

    @asynccontextmanager
    async def stream(
        self, path: str, *, params: dict[str, Any] | None = None
    ) -> AsyncIterator[httpx.Response]:
        r = await self.request("GET", path, params=params, stream=True)
        try:
            yield r
        finally:
            await r.aclose()

    async def _report(self, health: Health, reason: str | None) -> None:
        if health is Health.OK and self._health is Health.OK:
            return
        self._health = health
        try:
            await self._on_health(health, reason)
        except Exception:
            logger.exception("回报实例连接状态失败")

    async def get_json(self, path: str, **kw: Any) -> Any:
        r = await self.request("GET", path, **kw)
        if r.status_code == 404:
            raise NotFound(
                "NOT_FOUND_ON_INSTANCE", t("host.notFound", label=self.kind.label, path=path)
            )
        if r.status_code >= 400:
            raise self.rejected(r)
        return r.json()

    size_param = "per_page"
    max_per_page = 100

    async def page(
        self, path: str, params: dict[str, Any] | None = None, *, page: int = 1, per_page: int = 100
    ) -> list[Any]:
        per_page = min(per_page, self.max_per_page)
        body = await self.get_json(
            path, params={**(params or {}), "page": page, self.size_param: per_page}
        )
        if isinstance(body, dict):
            return list(body.get("data") or body.get("items") or [])
        return list(body)

    async def pages(
        self, path: str, params: dict[str, Any] | None = None
    ) -> AsyncIterator[list[Any]]:
        for n in range(1, self.max_pages + 1):
            items = await self.page(path, params, page=n, per_page=self.max_per_page)
            if items:
                yield items
            if len(items) < self.max_per_page:
                return
        logger.warning("%s %s 翻到了 %s 页上限，后面的没取", self.kind.label, path, self.max_pages)

    async def all_pages(self, path: str, params: dict[str, Any] | None = None) -> list[Any]:
        out: list[Any] = []
        async for batch in self.pages(path, params):
            out.extend(batch)
        return out

    def rejected(self, r: httpx.Response) -> Invalid:
        return Invalid(
            "INSTANCE_REJECTED",
            t("host.rejected", label=self.kind.label, status=r.status_code, error=error_text(r)),
            status=r.status_code,
        )

    def _unsupported(self, cap: Capability) -> NotSupported:
        return NotSupported(self.kind.cannot_reason(cap), capability=cap.value)

    async def invite(self, username: str) -> Any:
        raise NotSupported(t("host.noInviteNeeded", label=self.kind.label))

    async def invite_state(self, user_id: str) -> InviteState:
        return InviteState.ACCEPTED

    async def key_holder(self, fingerprint: str) -> Any:
        return None

    async def all_users(self) -> list[Any]:
        out: list[Any] = []
        for page in range(1, self.max_pages + 1):
            batch = await self.users(page)  # type: ignore[attr-defined]
            out.extend(batch.items)
            if not batch.more:
                break
        return out


def _why(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return t("host.timedOut")
    if isinstance(exc, AddressUnresolvable):
        return t("host.unresolved")
    return t("host.connectFailed")


def error_text(r: httpx.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        return r.text[:200] or r.reason_phrase
    if isinstance(body, dict):
        msg = body.get("message") or body.get("error_description") or body.get("error")
        if isinstance(msg, dict):
            return "；".join(
                f"{k} {'、'.join(map(str, v)) if isinstance(v, list) else v}"
                for k, v in msg.items()
            )
        if isinstance(msg, list):
            return "；".join(map(str, msg))
        if msg:
            return str(msg)
    return str(body)[:200]


def conflict(code: str, message: str, **details: Any) -> Conflict:
    return Conflict(code, message, **details)
