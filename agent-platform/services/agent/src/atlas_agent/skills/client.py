"""技能应用的 HTTP 客户端。内网免令牌。

★ 只带租户和本应用（X-Tenant-Id、X-Caller-App），不带使用者：技能目录、版本内容不随人变，是 Atlas
  替这个租户读、替它装。带上 X-Uid 的话技能应用会按这个人的「技能」应用权限判 —— 没有技能应用
  使用权的人（比如运营中心刚开通的企业的首个管理员）就读不到自己智能体的技能。谁能用哪个智能体由
  Atlas 判。
"""

from __future__ import annotations

from typing import Any

import httpx

from ..errors import CapabilityUnavailable
from ..outbound import outbound_headers

__all__ = ["SkillClient", "SkillServiceNotFound", "SkillServiceUnavailable"]

#: 技能应用在内网，连不上就该快速失败 —— 调用方都有缓存兜底
_TIMEOUT = httpx.Timeout(5.0, connect=2.0)


class SkillServiceUnavailable(CapabilityUnavailable):
    """技能应用不可用，且没有可用的缓存。run.failed 里对用户只说「系统忙」（system_fault）。"""

    system_fault = True


class SkillServiceNotFound(LookupError):
    """技能应用明确回答了 404 —— 与「连不上」不同，不该用缓存兜底。"""


def _headers() -> dict[str, str]:
    return {k: v for k, v in outbound_headers().items() if k in ("X-Tenant-Id", "X-Caller-App")}


class SkillClient:
    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base = base_url.rstrip("/")
        #: 测试注入（MockTransport / 技能应用的 ASGI app）；生产为 None
        self._transport = transport

    async def post(self, path: str, body: Any) -> Any:
        """写（开通新租户时按清单装技能）。4xx 也算不可用：只在开通时用，失败了运营中心重试。"""
        try:
            async with httpx.AsyncClient(
                timeout=_TIMEOUT, trust_env=False, transport=self._transport
            ) as client:
                resp = await client.post(f"{self._base}{path}", json=body, headers=_headers())
        except httpx.HTTPError as exc:
            raise SkillServiceUnavailable(f"技能应用不可用（{type(exc).__name__}）") from exc
        if resp.status_code >= 400:
            raise SkillServiceUnavailable(f"技能应用返回 {resp.status_code}：{resp.text[:200]}")
        return resp.json()

    async def get(self, path: str, **params: Any) -> Any:
        try:
            # ★ trust_env=False：技能应用在内网，绝不该经开发机的代理绕一圈
            async with httpx.AsyncClient(
                timeout=_TIMEOUT, trust_env=False, transport=self._transport
            ) as client:
                resp = await client.get(f"{self._base}{path}", params=params, headers=_headers())
        except httpx.HTTPError as exc:
            raise SkillServiceUnavailable(f"技能应用不可用（{type(exc).__name__}）") from exc
        if resp.status_code == 404:
            raise SkillServiceNotFound(path)
        if resp.status_code >= 400:
            raise SkillServiceUnavailable(f"技能应用返回 {resp.status_code}：{resp.text[:200]}")
        return resp.json()
