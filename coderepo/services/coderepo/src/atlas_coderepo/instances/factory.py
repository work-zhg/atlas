from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from functools import partial
from uuid import UUID

import httpx
from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind
from atlas_netguard import AddressGuard, pin

from ..errors import InstanceFailed, Invalid, NotSupported, Unavailable
from ..i18n import t
from .adapters import (
    GiteaFiles,
    GiteaHost,
    GitHubHost,
    GitHubTokenCache,
    GitLabHost,
    HealthReport,
    PlatformGitea,
)
from .files import FileHost
from .host import CodeHost
from .kinds import HostKind
from .model import Health, Instance

__all__ = ["HealthSink", "HostFactory"]

logger = logging.getLogger(__name__)

HealthSink = Callable[[UUID, Health, str | None], Awaitable[None]]


class HostFactory:
    def __init__(
        self,
        kms: KmsClient,
        *,
        timeout: float,
        max_pages: int,
        guard: AddressGuard,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._kms = kms
        self._http = httpx.AsyncClient(
            timeout=timeout, transport=transport or pin(httpx.AsyncHTTPTransport(), guard)
        )
        self._platform_http = httpx.AsyncClient(timeout=timeout, transport=transport)
        self._max_pages = max_pages
        self._tokens = GitHubTokenCache()
        self.health_sink: HealthSink | None = None

    async def aclose(self) -> None:
        await self._http.aclose()
        await self._platform_http.aclose()

    async def _secret(self, instance: Instance) -> str:
        try:
            return (await self._kms.decrypt(instance.credential_kms)).get_secret_value()
        except KmsError as exc:
            if exc.kind is KmsErrorKind.UNAVAILABLE:
                raise Unavailable("KMS_UNAVAILABLE", t("kms.unavailable")) from exc
            logger.warning("解不开实例的凭据：%s", exc.message)
            raise InstanceFailed("KMS_REJECTED", t("instance.badCredential")) from exc

    def _reporter(self, instance: Instance) -> HealthReport | None:
        sink = self.health_sink
        return partial(sink, instance.instance_uuid) if sink else None

    async def build(self, instance: Instance) -> CodeHost:
        return self.build_raw(
            instance.host_kind,
            instance.base_url,
            await self._secret(instance),
            github_app_id=instance.github_app_id,
            github_installation_id=instance.github_installation_id,
            health=instance.health_state,
            on_health=self._reporter(instance),
        )

    async def platform(self, instance: Instance) -> PlatformGitea:
        return PlatformGitea(
            self._platform_http,
            base_url=instance.base_url,
            token=await self._secret(instance),
            health=instance.health_state,
            on_health=self._reporter(instance),
            max_pages=self._max_pages,
        )

    async def files(self, instance: Instance) -> FileHost:
        if instance.provided:
            return await self.platform(instance)
        if instance.host_kind is not HostKind.GITEA:
            raise NotSupported(t("host.filesUnsupported", label=instance.host_kind.label))
        return GiteaFiles(
            self._http,
            base_url=instance.base_url,
            token=await self._secret(instance),
            health=instance.health_state,
            on_health=self._reporter(instance),
            max_pages=self._max_pages,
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
        common = {"health": health, "on_health": on_health, "max_pages": self._max_pages}
        if kind is HostKind.GITLAB:
            return GitLabHost(self._http, base_url=base_url, token=secret, **common)
        if kind is HostKind.GITEA:
            return GiteaHost(self._http, base_url=base_url, token=secret, **common)
        if not github_app_id or not github_installation_id:
            raise Invalid("GITHUB_APP_REQUIRED", t("github.idsRequired"))
        return GitHubHost(
            self._http,
            base_url=base_url,
            app_id=github_app_id,
            installation_id=github_installation_id,
            private_key=secret,
            tokens=self._tokens,
            **common,
        )
