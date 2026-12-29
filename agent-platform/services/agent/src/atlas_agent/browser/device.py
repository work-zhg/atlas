from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

from atlas_base import Text

from ..device.gateway import DeviceGateway, DeviceStatus, GatewayUnavailable, message_of
from ..i18n import t
from ..repositories.device import DeviceRepository
from .host import BrowserUnavailable, screen_of

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from ..db.models import Device, Thread

__all__ = [
    "DeviceBrowser",
    "DeviceBrowserHost",
    "DeviceBrowserUnavailable",
    "DeviceUnavailable",
    "DeviceViewRoute",
    "on_device",
]

logger = logging.getLogger(__name__)


def on_device(thread: Thread) -> bool:
    return thread.device_uuid is not None


class DeviceUnavailable(Enum):
    OFFLINE = t("device.offline")
    NOT_INSTALLED = t("device.noBrowser")
    REMOTE_VIEW_OFF = t("device.noRemoteView")
    REVOKED = t("device.revoked")
    NOT_OWNER = t("device.chatNotYours")

    def message(self, name: str = "") -> Text:
        return self.value.fill(name=name)


class DeviceBrowserUnavailable(BrowserUnavailable):
    def __init__(self, reason: DeviceUnavailable, name: str = "") -> None:
        super().__init__(reason.message(name))
        self.reason = reason


@dataclass(frozen=True)
class DeviceBrowser:
    device: Device
    status: DeviceStatus

    @property
    def name(self) -> str:
        return self.device.name


@dataclass(frozen=True)
class DeviceViewRoute:
    url: str
    token: str


class DeviceBrowserHost:
    kind = "device"
    saves_logins = False

    def __init__(self, session: AsyncSession, gateway: DeviceGateway) -> None:
        self._session = session
        self._gateway = gateway

    async def ensure(self, thread: Thread, *, view: bool = True) -> DeviceBrowser:
        device = await self._device(thread)
        try:
            status = await self._gateway.presence(str(device.device_uuid))
        except GatewayUnavailable as exc:
            logger.warning("查设备 %s 在不在线时设备网关不可用：%s", device.device_uuid, exc)
            raise
        if status is None:
            raise DeviceBrowserUnavailable(DeviceUnavailable.OFFLINE, device.name)
        browser = status.browser
        if not browser.get("installed"):
            raise DeviceBrowserUnavailable(DeviceUnavailable.NOT_INSTALLED, device.name)
        if view and browser.get("remote_view") is False:
            raise DeviceBrowserUnavailable(DeviceUnavailable.REMOTE_VIEW_OFF, device.name)
        return DeviceBrowser(device, status)

    async def _device(self, thread: Thread) -> Device:
        device = await DeviceRepository(self._session).get(thread.device_uuid)  # type: ignore[arg-type]
        if device is None or device.owner_uuid != thread.created_by_uuid:
            raise DeviceBrowserUnavailable(DeviceUnavailable.NOT_OWNER)
        if device.status != "active":
            raise DeviceBrowserUnavailable(DeviceUnavailable.REVOKED, device.name)
        return device

    async def open_takeover(self, thread: Thread, takeover_id: str, url: str) -> dict[str, Any]:
        browser = await self.ensure(thread)
        return await self._ask(
            browser,
            {
                "op": "takeover.open",
                "thread": str(thread.thread_uuid),
                "screen": screen_of(thread),
                "takeover": takeover_id,
                "url": url,
            },
        )

    async def close_takeover(self, thread: Thread, takeover_id: str) -> None:
        browser = await self.ensure(thread, view=False)
        await self._ask(
            browser,
            {"op": "takeover.close", "thread": str(thread.thread_uuid), "takeover": takeover_id},
        )

    async def running(self, thread: Thread) -> bool:
        try:
            browser = await self.ensure(thread, view=False)
            answer = await self._ask(browser, {"op": "status", "screen": screen_of(thread)})
        except (BrowserUnavailable, GatewayUnavailable):
            return False
        return bool(answer.get("running")) and answer.get("slot") is not None

    async def clipboard_set(self, thread: Thread, text: str) -> None:
        await self._ask(await self.ensure(thread), {"op": "clipboard.set", "text": text})

    async def clipboard_get(self, thread: Thread) -> str:
        answer = await self._ask(await self.ensure(thread), {"op": "clipboard.get"})
        return str(answer.get("text") or "")

    async def view_route(self, thread: Thread) -> DeviceViewRoute:
        browser = await self.ensure(thread)
        url, token = self._gateway.view_url(
            browser.status, str(thread.thread_uuid), screen_of(thread)
        )
        return DeviceViewRoute(url, token)

    async def _ask(self, browser: DeviceBrowser, body: dict[str, Any]) -> dict[str, Any]:
        status, answer = await self._gateway.browser(browser.status, body)
        if status == 503:
            raise DeviceBrowserUnavailable(DeviceUnavailable.OFFLINE, browser.name)
        if status != 200:
            raise BrowserUnavailable(message_of(answer))
        return answer if isinstance(answer, dict) else {}
