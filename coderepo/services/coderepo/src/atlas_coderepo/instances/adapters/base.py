"""三个适配器共用的 HTTP 底座：错误翻译、连接状态回报、分页。

    连不上、超时、5xx      → 回报「连不上」，抛 INSTANCE_UNREACHABLE（503）
    401、403              → 回报「令牌失效」，抛 INSTANCE_UNAUTHORIZED（503），不重试
                            （403 是业务拒绝的调用可以关掉这条：forbidden_is_token=False）
    其他 4xx              → 原样交给调用方判断（404 没有、409 已存在……）
    成功                  → 之前不正常的，回报「正常」

★ httpx 客户端由 HostFactory 共用（连接池），这里只拼请求。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import httpx

from ...errors import Conflict, InstanceFailed, Invalid, NotFound, NotSupported
from ..host import InviteState
from ..kinds import Capability, HostKind
from ..model import Health

__all__ = ["HealthReport", "HttpHost"]

logger = logging.getLogger(__name__)

#: 回报连接状态（由实例领域写进 cr_instance，独立事务）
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

    # ── 子类提供

    async def _auth_headers(self) -> dict[str, str]:
        raise NotImplementedError

    def _rate_limited(self, r: httpx.Response) -> bool:
        return r.status_code == 429

    # ── 请求

    def _url(self, path: str) -> str:
        return path if path.startswith("http") else f"{self.api_url}{path}"

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        headers: dict[str, str] | None = None,
        forbidden_is_token: bool = True,
        auth: dict[str, str] | None = None,
    ) -> httpx.Response:
        title = self.kind.title
        try:
            r = await self._http.request(
                method,
                self._url(path),
                params={k: v for k, v in (params or {}).items() if v is not None},
                json=json,
                headers={
                    **(auth if auth is not None else await self._auth_headers()),
                    **(headers or {}),
                },
            )
        except httpx.HTTPError as exc:
            reason = f"{type(exc).__name__}：{exc}"[:300]
            await self._report(Health.UNREACHABLE, reason)
            raise InstanceFailed("INSTANCE_UNREACHABLE", f"{title} 连不上：{reason}") from exc
        if self._rate_limited(r):
            raise InstanceFailed("INSTANCE_RATE_LIMITED", f"{title} 限流了，请稍后再试")
        if r.status_code >= 500:
            reason = f"{title} 返回 {r.status_code}"
            await self._report(Health.UNREACHABLE, reason)
            raise InstanceFailed("INSTANCE_UNREACHABLE", f"{reason}，请稍后再试")
        if r.status_code == 401 or (r.status_code == 403 and forbidden_is_token):
            reason = f"{r.status_code}：{error_text(r)}"[:300]
            await self._report(Health.UNAUTHORIZED, reason)
            raise InstanceFailed(
                "INSTANCE_UNAUTHORIZED",
                f"{title} 拒绝了本系统的令牌（{reason}）：请实例管理员更新令牌",
            )
        if r.status_code < 400:
            await self._report(Health.OK, None)
        return r

    async def _report(self, health: Health, reason: str | None) -> None:
        if health is Health.OK and self._health is Health.OK:
            return
        self._health = health
        try:
            await self._on_health(health, reason)
        except Exception:  # 回报失败不影响这次调用的结果
            logger.exception("回报实例连接状态失败")

    async def get_json(self, path: str, **kw: Any) -> Any:
        r = await self.request("GET", path, **kw)
        if r.status_code == 404:
            raise NotFound("NOT_FOUND_ON_INSTANCE", f"{self.kind.title} 上没有找到：{path}")
        if r.status_code >= 400:
            raise self.rejected(r)
        return r.json()

    #: 每页条数的参数名：GitLab、GitHub 是 per_page，Gitea 是 limit
    size_param = "per_page"
    #: 一页最多多少条：Gitea 默认只给 50
    max_per_page = 100

    async def page(
        self, path: str, params: dict[str, Any] | None = None, *, page: int = 1, per_page: int = 100
    ) -> list[Any]:
        """取一页。返回体是列表，或 {"data": [...]}（Gitea 搜索）、
        {"items": [...]}（GitHub 搜索）。"""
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
        """逐页取，直到某页不满或到页数上限。"""
        for n in range(1, self.max_pages + 1):
            items = await self.page(path, params, page=n, per_page=self.max_per_page)
            if items:
                yield items
            if len(items) < self.max_per_page:
                return
        logger.warning("%s %s 翻到了 %s 页上限，后面的没取", self.kind.title, path, self.max_pages)

    async def all_pages(self, path: str, params: dict[str, Any] | None = None) -> list[Any]:
        out: list[Any] = []
        async for batch in self.pages(path, params):
            out.extend(batch)
        return out

    def rejected(self, r: httpx.Response) -> Invalid:
        return Invalid(
            "INSTANCE_REJECTED",
            f"{self.kind.title} 拒绝了（{r.status_code}）：{error_text(r)}",
            status=r.status_code,
        )

    # ── 默认不支持的操作（由能力表决定，这里是兜底）

    def _unsupported(self, cap: Capability) -> NotSupported:
        return NotSupported(self.kind.cannot_reason(cap), capability=cap.value)

    async def invite(self, username: str) -> Any:
        raise NotSupported(f"{self.kind.title} 能直接建账号，不需要邀请")

    async def invite_state(self, user_id: str) -> InviteState:
        return InviteState.ACCEPTED

    async def key_holder(self, fingerprint: str) -> Any:
        return None

    async def all_users(self) -> list[Any]:
        out: list[Any] = []
        for page in range(1, self.max_pages + 1):
            batch = await self.users(page)  # type: ignore[attr-defined]
            out.extend(batch)
            if len(batch) < self.max_per_page:
                break
        return out


def error_text(r: httpx.Response) -> str:
    """实例返回的错误说明：GitLab {"message": …} / {"error": …}，GitHub {"message": …}，
    Gitea {"message": …}；message 也可能是 {字段: [原因]}。"""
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
