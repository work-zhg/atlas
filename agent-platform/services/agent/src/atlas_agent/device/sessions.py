from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import said
from sqlalchemy import update

from ..browser.host import screen_of
from ..cli.host import HostAccess, HostUnavailable
from ..db.models import Device, Thread
from ..errors import AppError, NotFound
from ..i18n import t
from ..repositories.device import DeviceRepository
from .files import DeviceFileError, ProjectList
from .gateway import (
    DeviceGateway,
    DeviceStatus,
    GatewayUnavailable,
    SessionGrant,
    Upstream,
    message_of,
)

if TYPE_CHECKING:
    from atlas_engine.contracts.spec import CliSpec
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..cli.capabilities import CliCapabilities
    from .registry import DeviceRevoked

__all__ = [
    "CapabilityHandover",
    "DeviceChoice",
    "DeviceOffline",
    "DevicePlacement",
    "DeviceSessions",
    "InvalidPlacement",
    "LaunchSpec",
    "PlacementPolicy",
]

logger = logging.getLogger(__name__)

MODEL_UPSTREAM = "model"


class DeviceOffline(HostUnavailable):
    def __init__(self, name: str) -> None:
        super().__init__(
            t("device.offline", name=name),
            kind="device_offline",
        )


class InvalidPlacement(AppError):
    status_code = 400
    code = "INVALID_PLACEMENT"


@dataclass(frozen=True)
class DevicePlacement:
    device_uuid: UUID
    project_dir: str

    @staticmethod
    def default_dir(cli: CliSpec, root_thread: UUID) -> str:
        return str(PurePosixPath(cli.default_project_dir.strip()) / str(root_thread))

    @staticmethod
    def check_dir(raw: str) -> str:
        path = PurePosixPath(raw.strip() or ".")
        if path == PurePosixPath("."):
            raise InvalidPlacement(t("device.folderRequired"))
        if not (path.is_absolute() or path.parts[0] == "~") or ".." in path.parts:
            raise InvalidPlacement(t("device.badFolder"), project_dir=raw)
        return str(path)


class PlacementPolicy:
    def __init__(self, devices: DeviceRepository) -> None:
        self._devices = devices

    async def choose(
        self,
        owner: UUID,
        cli: CliSpec,
        *,
        root_thread: UUID,
        device: UUID | None = None,
        project_dir: str | None = None,
    ) -> DevicePlacement:
        if device is not None:
            found = await self._devices.get(device)
            if found is None or found.owner_uuid != owner or found.status != "active":
                raise InvalidPlacement(t("device.ownOnly"), device_id=str(device))
        else:
            found = await self._devices.default_of(owner)
            if found is None:
                raise InvalidPlacement(t("device.nonePaired"))
        directory = (
            DevicePlacement.check_dir(project_dir)
            if project_dir is not None and project_dir.strip()
            else DevicePlacement.default_dir(cli, root_thread)
        )
        return DevicePlacement(found.device_uuid, directory)


@dataclass(frozen=True)
class LaunchSpec:
    cli_type: str
    project_dir: str
    mode: str | None
    model: dict[str, Any] | None = None
    create_dir: bool = True
    browser: dict[str, str] | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "cli_type": self.cli_type,
            "project_dir": self.project_dir,
            "mode": self.mode,
            "create_dir": self.create_dir,
        }
        if self.model is not None:
            out["model"] = self.model
        if self.browser is not None:
            out["browser"] = self.browser
        return out


class CapabilityHandover:
    def __init__(self, gateway: DeviceGateway) -> None:
        self._gateway = gateway

    async def hand_over(
        self,
        thread: Thread,
        placement: DevicePlacement,
        cli: CliSpec,
        caps: CliCapabilities,
        status: DeviceStatus,
    ) -> HostAccess:
        upstreams, model = self._upstreams(caps, cli)
        launch = LaunchSpec(
            cli_type=cli.cli_type,
            project_dir=placement.project_dir,
            mode=caps.permission_mode,
            model=model,
            browser=session_env_of(thread) if caps.browser is not None else None,
        )
        thread_id = str(thread.thread_uuid)
        grant = await self._gateway.register(
            thread_id,
            device_uuid=str(placement.device_uuid),
            owner_uuid=str(thread.created_by_uuid),
            launch=launch.to_json(),
            upstreams=upstreams,
        )
        url, token = self._gateway.host_url(status, thread_id)
        return HostAccess(url, token, self._device_view(caps, grant))

    @staticmethod
    def _upstreams(
        caps: CliCapabilities, cli: CliSpec
    ) -> tuple[list[Upstream], dict[str, Any] | None]:
        upstreams = [
            Upstream(_mcp_upstream(server), "mcp", str(server["url"]), _headers_of(server))
            for server in caps.mcp_servers
        ]
        if cli.model_source == "local_login":
            return upstreams, None
        if caps.model is None:
            raise HostUnavailable(
                t(
                    "device.platformModel",
                    cli_type=cli.cli_type,
                ),
                kind="model_unavailable",
            )
        m = caps.model
        upstreams.append(
            Upstream(
                MODEL_UPSTREAM,
                "model",
                m.base_url,
                {"Authorization": f"Bearer {m.key}", **m.headers},
            )
        )
        model = {
            "upstream": MODEL_UPSTREAM,
            "model": m.model,
            "small_model": m.small_model,
            "prompt_cache": m.prompt_cache,
        }
        return upstreams, model

    @staticmethod
    def _device_view(caps: CliCapabilities, grant: SessionGrant) -> CliCapabilities:
        servers = [
            {
                **server,
                "url": grant.endpoints[_mcp_upstream(server)],
                "headers": [{"name": "Authorization", "value": f"Bearer {grant.token}"}],
            }
            for server in caps.mcp_servers
        ]
        return replace(caps, mcp_servers=servers, model=None)


def _mcp_upstream(server: dict[str, Any]) -> str:
    return "mcp-" + hashlib.sha1(str(server["name"]).encode()).hexdigest()[:12]


def _headers_of(server: dict[str, Any]) -> dict[str, str]:
    return {str(h["name"]): str(h["value"]) for h in server.get("headers") or []}


@dataclass(frozen=True)
class DeviceChoice:
    device: Device
    status: DeviceStatus | None = None
    has_cli: bool = False

    @property
    def online(self) -> bool:
        return self.status is not None

    @property
    def selectable(self) -> bool:
        return self.online and self.has_cli


@dataclass
class DeviceSessions:
    sessionmaker: async_sessionmaker[AsyncSession]
    gateway: DeviceGateway
    _handover: CapabilityHandover = field(init=False)

    def __post_init__(self) -> None:
        self._handover = CapabilityHandover(self.gateway)

    async def ensure(self, thread: Thread, cli: CliSpec, caps: CliCapabilities) -> HostAccess:
        placement, device = await self._placement_of(thread, cli)
        try:
            status = await self.gateway.presence(str(device.device_uuid))
        except GatewayUnavailable as exc:
            logger.warning("查设备 %s 在不在线时设备网关不可用：%s", device.device_uuid, exc)
            raise
        if status is None:
            raise DeviceOffline(device.name)
        if cli.cli_type not in status.clis:
            raise HostUnavailable(
                t(
                    "device.noCli",
                    device_name=device.name,
                    cli_type=cli.cli_type,
                ),
                kind="cli_not_installed",
            )
        if caps.browser is not None and not status.browser.get("installed"):
            raise HostUnavailable(
                t(
                    "device.agentNeedsBrowser",
                    device_name=device.name,
                ),
                kind="browser_not_installed",
            )
        return await self._handover.hand_over(thread, placement, cli, caps, status)

    async def _placement_of(self, thread: Thread, cli: CliSpec) -> tuple[DevicePlacement, Device]:
        async with self.sessionmaker() as session:
            devices = DeviceRepository(session)
            if thread.device_uuid is not None and thread.device_project_dir:
                placement = DevicePlacement(thread.device_uuid, thread.device_project_dir)
            else:
                try:
                    placement = await PlacementPolicy(devices).choose(
                        thread.created_by_uuid,
                        cli,
                        root_thread=thread.root_thread_uuid or thread.thread_uuid,
                    )
                except InvalidPlacement as exc:
                    raise HostUnavailable(exc.message, kind="device_unavailable") from exc
                await session.execute(
                    update(Thread)
                    .where(Thread.thread_uuid == thread.thread_uuid, Thread.device_uuid.is_(None))
                    .values(
                        device_uuid=placement.device_uuid,
                        device_project_dir=placement.project_dir,
                    )
                )
                await session.commit()
                thread.place_on(placement.device_uuid, placement.project_dir)
            device = await devices.get(placement.device_uuid)
        if device is None or device.owner_uuid != thread.created_by_uuid:
            raise HostUnavailable(t("device.chatNotYours"), kind="device_forbidden")
        if device.status != "active":
            raise HostUnavailable(
                t(
                    "device.chatRevoked",
                    device_name=device.name,
                ),
                kind="device_revoked",
            )
        return placement, device

    async def choices(self, owner: UUID, cli_type: str) -> list[DeviceChoice]:
        async with self.sessionmaker() as session:
            devices = await DeviceRepository(session).list(owner)
        statuses = await self.statuses([str(d.device_uuid) for d in devices])
        return [
            DeviceChoice(
                device=d,
                status=(status := statuses.get(str(d.device_uuid))),
                has_cli=status is not None and cli_type in status.clis,
            )
            for d in devices
        ]

    async def statuses(self, device_ids: list[str]) -> dict[str, DeviceStatus]:
        if not device_ids or not self.gateway.configured:
            return {}
        try:
            return await self.gateway.presence_of(device_ids)
        except GatewayUnavailable as exc:
            logger.warning("查设备在线状态时设备网关不可用：%s", exc)
            return {}

    async def projects(self, owner: UUID, device_uuid: UUID) -> ProjectList:
        async with self.sessionmaker() as session:
            device = await DeviceRepository(session).get(device_uuid)
        if device is None or device.owner_uuid != owner or device.status != "active":
            raise NotFound(t("device.missing", device_uuid=device_uuid), device_id=str(device_uuid))
        status = await self.gateway.presence(str(device_uuid))
        if status is None:
            raise DeviceFileError(said(DeviceOffline(device.name)), code="DEVICE_OFFLINE")
        resp = await self.gateway.files(status, "roots")
        if resp.status != 200 or not isinstance(resp.body, dict):
            raise DeviceFileError(message_of(resp.body), status=502)
        return ProjectList.model_validate(resp.body)

    async def release(self, thread_uuid: UUID) -> None:
        if not self.gateway.configured:
            return
        try:
            await self.gateway.revoke(str(thread_uuid))
        except GatewayUnavailable as exc:
            logger.warning("作废会话 %s 的设备登记失败：%s", thread_uuid, exc)

    async def on_device_revoked(self, event: DeviceRevoked) -> None:
        if not self.gateway.configured:
            return
        try:
            await self.gateway.disconnect(str(event.device_uuid))
        except GatewayUnavailable as exc:
            logger.warning("吊销设备 %s 时设备网关不可用：%s", event.device_uuid, exc)


def session_env_of(thread: Thread) -> dict[str, str]:
    return {"session": str(thread.thread_uuid), "screen": screen_of(thread)}
