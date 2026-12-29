from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

from atlas_base import said

from ..browser.host import session_env
from ..domain.cli_adapters import CliImageMissing
from ..i18n import t
from ..sandbox.base.execution.values import agent_env

if TYPE_CHECKING:
    from atlas_engine.contracts.spec import CliSpec

    from ..db.models import Thread
    from ..sandbox.session_pod import PodProvider
    from .capabilities import CliCapabilities

__all__ = ["CliHost", "HostAccess", "HostRouter", "HostUnavailable", "PodHost"]


class HostAccess(NamedTuple):
    url: str
    token: str
    caps: CliCapabilities
    outlives_link: bool = False


class HostUnavailable(RuntimeError):
    def __init__(self, message: str, *, kind: str = "host_unavailable") -> None:
        super().__init__(message)
        self.kind = kind


class CliHost(Protocol):
    async def ensure(self, thread: Thread, cli: CliSpec, caps: CliCapabilities) -> HostAccess: ...


class PodHost:
    def __init__(self, pods: PodProvider) -> None:
        self._pods = pods

    async def ensure(self, thread: Thread, cli: CliSpec, caps: CliCapabilities) -> HostAccess:
        env = agent_env(caps.agent_name, thread.thread_uuid, caps.locale)
        extra: dict[str, Any] = {}
        if caps.browser is not None:
            cli = replace(cli, image=caps.browser.image)
            extra["browser"] = True
            env |= session_env(thread)
        try:
            endpoint = await self._pods.ensure(
                thread, cli, model=caps.model, credentials=caps.credentials, agent_env=env, **extra
            )
        except CliImageMissing as exc:
            raise HostUnavailable(said(exc), kind="cli_image_missing") from exc
        return HostAccess(endpoint.url, endpoint.token, caps, outlives_link=True)


class HostRouter:
    def __init__(self, pods: CliHost, devices: CliHost | None = None) -> None:
        self._pods = pods
        self._devices = devices

    async def ensure(self, thread: Thread, cli: CliSpec, caps: CliCapabilities) -> HostAccess:
        if not cli.on_device:
            return await self._pods.ensure(thread, cli, caps)
        if self._devices is None:
            raise HostUnavailable(t("cli.noGateway"), kind="device_unavailable")
        return await self._devices.ensure(thread, cli, caps)
