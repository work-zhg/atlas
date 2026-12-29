from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import said
from atlas_engine.contracts import TakeoverLogin
from atlas_engine.runtime import TakeoverAsk

from ..db.models import Approval, Run, Thread
from ..db.session import fetch_one
from ..device.gateway import GatewayUnavailable
from ..errors import Conflict, Forbidden, NotFound
from ..i18n import t
from ..sandbox.base.lifecycle.runtime import SandboxGone
from .daemon import DaemonClient, DaemonError
from .device import DeviceBrowserHost, on_device
from .host import BrowserHosts, BrowserUnavailable, screen_of, spec_of_thread
from .login import LoginVault

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from ..approval import ApprovalService

__all__ = ["LoginCapture", "Takeover", "TakeoverDesk", "TakeoverPolicy", "TakeoverUnavailable"]

logger = logging.getLogger(__name__)


class TakeoverUnavailable(Conflict):
    code = "TAKEOVER_UNAVAILABLE"


@dataclass(frozen=True)
class Takeover:
    approval: Approval
    run: Run
    thread: Thread

    @property
    def id(self) -> UUID:
        return self.approval.approval_uuid

    @property
    def ask(self) -> TakeoverAsk:
        return TakeoverAsk.parse(self.approval.args)

    def pending(self) -> bool:
        return self.approval.status == "pending"

    def owned_by(self, user: UUID) -> bool:
        return self.thread.owned_by_agent or self.thread.created_by_uuid == user


class TakeoverPolicy:
    def may_handle(self, takeover: Takeover, user: UUID) -> None:
        if not takeover.owned_by(user):
            raise Forbidden(t("takeover.creatorOnly"))
        if not takeover.pending():
            raise Conflict(t("takeover.settled"), approval_id=str(takeover.id))


class LoginCapture:
    def __init__(self, daemon: DaemonClient, vault: LoginVault) -> None:
        self._daemon = daemon
        self._vault = vault

    async def capture(self, takeover: Takeover, hosts: BrowserHosts) -> TakeoverLogin:
        thread = takeover.thread
        try:
            ref = await hosts.current(thread)
            if ref is None:
                raise BrowserUnavailable(t("browser.gone"))
            captured = await self._daemon.takeover_close(ref, str(takeover.id))
            sites = captured.sites()
            if sites:
                await self._vault.save(
                    thread.owner_uuid,
                    captured.state.only(sites),
                    sites=sites,
                    thread=thread.thread_uuid,
                )
        except Exception:
            logger.warning("接管 %s 交还时存登录态失败", takeover.id, exc_info=True)
            return {"saved": False, "sites": []}
        return {"saved": True, "sites": sorted(s.name for s in sites)}


class TakeoverDesk:
    def __init__(
        self,
        session: AsyncSession,
        approvals: ApprovalService,
        hosts: BrowserHosts | None,
        daemon: DaemonClient | None,
        vault: LoginVault | None,
        *,
        device: DeviceBrowserHost | None = None,
        policy: TakeoverPolicy | None = None,
    ) -> None:
        self._session = session
        self._approvals = approvals
        self._hosts = hosts
        self._daemon = daemon
        self._capture = LoginCapture(daemon, vault) if daemon and vault else None
        self._device = device
        self._policy = policy or TakeoverPolicy()

    async def get(self, approval_id: UUID) -> Takeover:
        approval = await self._approvals.get(approval_id)
        if approval is None or approval.kind != "takeover":
            raise NotFound(t("takeover.missing"), approval_id=str(approval_id))
        run = await fetch_one(self._session, Run, Run.run_uuid == approval.run_uuid)
        thread = (
            await fetch_one(self._session, Thread, Thread.thread_uuid == run.thread_uuid)
            if run is not None
            else None
        )
        if run is None or thread is None:
            raise NotFound(t("takeover.chatGone"), approval_id=str(approval_id))
        return Takeover(approval, run, thread)

    async def open(self, user: UUID, approval_id: UUID) -> Takeover:
        takeover = await self.get(approval_id)
        self._policy.may_handle(takeover, user)
        if on_device(takeover.thread):
            await self._open_on_device(takeover)
            return takeover
        if self._hosts is None or self._daemon is None:
            raise TakeoverUnavailable(t("browser.disabled"), approval_id=str(approval_id))
        spec = await spec_of_thread(self._session, takeover.thread, takeover.run.agent_version_uuid)
        try:
            ref = await self._hosts.ensure(takeover.thread, spec)
            await self._daemon.takeover_open(
                ref, str(takeover.id), takeover.ask.url, screen=screen_of(takeover.thread)
            )
        except (BrowserUnavailable, DaemonError, SandboxGone) as exc:
            raise TakeoverUnavailable(
                t("takeover.cantOpen", exc=exc), approval_id=str(approval_id)
            ) from exc
        except Exception as exc:
            logger.warning("打开接管 %s 失败", approval_id, exc_info=True)
            raise TakeoverUnavailable(
                t("takeover.browserFailed", exc=exc), approval_id=str(approval_id)
            ) from exc
        return takeover

    async def _open_on_device(self, takeover: Takeover) -> None:
        if self._device is None:
            raise TakeoverUnavailable(t("takeover.noGateway"), approval_id=str(takeover.id))
        try:
            await self._device.open_takeover(takeover.thread, str(takeover.id), takeover.ask.url)
        except BrowserUnavailable as exc:
            raise TakeoverUnavailable(said(exc), approval_id=str(takeover.id)) from exc
        except GatewayUnavailable as exc:
            logger.warning("打开接管 %s 时设备网关不可用：%s", takeover.id, exc)
            raise TakeoverUnavailable(
                t("takeover.gatewayDown"), approval_id=str(takeover.id)
            ) from exc

    async def hand_back(self, user: UUID, approval_id: UUID, note: str | None) -> dict[str, Any]:
        takeover = await self.get(approval_id)
        self._policy.may_handle(takeover, user)
        if on_device(takeover.thread):
            await self._close_on_device(takeover)
            await self._approvals.decide_takeover(approval_id, "approved", by=user, note=note)
            return {"decision": "approved", "login": None}
        if self._capture is None or self._hosts is None:
            raise TakeoverUnavailable(t("browser.disabled"), approval_id=str(approval_id))
        login = await self._capture.capture(takeover, self._hosts)
        await self._approvals.decide_takeover(
            approval_id, "approved", by=user, note=note, login=dict(login)
        )
        return {"decision": "approved", "login": login}

    async def decline(self, user: UUID, approval_id: UUID, note: str | None) -> dict[str, Any]:
        takeover = await self.get(approval_id)
        self._policy.may_handle(takeover, user)
        await self._approvals.decide_takeover(approval_id, "rejected", by=user, note=note)
        if on_device(takeover.thread):
            await self._close_on_device(takeover)
            return {"decision": "rejected"}
        try:
            if self._hosts is not None and self._daemon is not None:
                ref = await self._hosts.current(takeover.thread)
                if ref is not None:
                    await self._daemon.takeover_close(ref, str(takeover.id))
        except Exception:
            logger.info("接管 %s 不处理后关窗口失败（守护下次开接管时清掉）", approval_id)
        return {"decision": "rejected"}

    async def _close_on_device(self, takeover: Takeover) -> None:
        if self._device is None:
            return
        try:
            await self._device.close_takeover(takeover.thread, str(takeover.id))
        except Exception:
            logger.info("接管 %s 关电脑上的窗口失败（电脑不在线？）", takeover.id, exc_info=True)
