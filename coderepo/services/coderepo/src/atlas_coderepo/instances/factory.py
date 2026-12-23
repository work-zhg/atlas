"""HostFactory：按类型选适配器，凭据经 KMS 客户端解开（客户端库缓存 5 分钟）。

★ httpx 客户端整个进程共用一个（连接池）；GitHub 的安装令牌也在这里缓存。
★ trust_env=True：部署时可以用 HTTPS_PROXY 访问 github.com 这类外网实例（内网实例写进 NO_PROXY）。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from functools import partial
from uuid import UUID

import httpx
from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind

from ..errors import InstanceFailed, Invalid, Unavailable
from .adapters import GiteaHost, GitHubHost, GitHubTokenCache, GitLabHost
from .host import CodeHost
from .kinds import HostKind
from .model import Health, Instance

__all__ = ["HealthSink", "HostFactory"]

logger = logging.getLogger(__name__)

#: 把连接状态写回 cr_instance（独立事务）
HealthSink = Callable[[UUID, Health, str | None], Awaitable[None]]


class HostFactory:
    def __init__(
        self,
        kms: KmsClient,
        *,
        timeout: float,
        max_pages: int,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._kms = kms
        self._http = httpx.AsyncClient(
            timeout=timeout, transport=transport, trust_env=transport is None
        )
        self._max_pages = max_pages
        self._tokens = GitHubTokenCache()
        self.health_sink: HealthSink | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def build(self, instance: Instance) -> CodeHost:
        try:
            credential = instance.credential
            secret = (await self._kms.decrypt(credential.secret_kms)).get_secret_value()
        except KmsError as exc:
            if exc.kind is KmsErrorKind.UNAVAILABLE:
                raise Unavailable("KMS_UNAVAILABLE", "密钥管理服务暂时连不上，请稍后重试") from exc
            logger.warning("解不开实例的凭据：%s", exc.message)
            raise InstanceFailed(
                "KMS_REJECTED", "解不开这个实例的凭据，请实例管理员重新填一次令牌"
            ) from exc
        sink = self.health_sink
        return self.build_raw(
            instance.host_kind,
            instance.base_url,
            secret,
            github_app_id=credential.github_app_id,
            github_installation_id=credential.github_installation_id,
            health=instance.health_state,
            on_health=partial(sink, instance.instance_uuid) if sink else None,
        )

    def build_raw(
        self,
        kind: HostKind,
        base_url: str,
        secret: str,
        *,
        github_app_id: int | None = None,
        github_installation_id: int | None = None,
        health: Health = Health.OK,
        on_health: Callable[[Health, str | None], Awaitable[None]] | None = None,
    ) -> CodeHost:
        """接入前测试连接也用它（凭据还是明文、实例还没存）。"""
        common = {"health": health, "on_health": on_health, "max_pages": self._max_pages}
        if kind is HostKind.GITLAB:
            return GitLabHost(self._http, base_url=base_url, token=secret, **common)
        if kind is HostKind.GITEA:
            return GiteaHost(self._http, base_url=base_url, token=secret, **common)
        if not github_app_id or not github_installation_id:
            raise Invalid("GITHUB_APP_REQUIRED", "GitHub 实例要填 App id 和安装号")
        return GitHubHost(
            self._http,
            base_url=base_url,
            app_id=github_app_id,
            installation_id=github_installation_id,
            private_key=secret,
            tokens=self._tokens,
            **common,
        )
