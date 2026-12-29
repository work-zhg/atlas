from __future__ import annotations

import asyncio
import contextlib
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import urlparse
from uuid import UUID

from atlas_base import heard, said
from atlas_engine.contracts.events import EventType
from atlas_host import CloseCode, HostErrorCode, methods
from atlas_jsonrpc import ChannelClosed, RpcFault

from ..i18n import t
from ..repositories.cli_session import CliSessionRepository
from .client import HostClient, HostUnreachable
from .outcome import TurnAbort, failed, fault_intent
from .translate.acp_v1 import EventIntent

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = [
    "CliSession",
    "CliSessionStore",
    "DbCliSessions",
    "HostEndpoint",
    "ReconnectPolicy",
    "SessionLink",
    "TurnInbox",
]

logger = logging.getLogger(__name__)

_OPEN_TIMEOUT_S = 150.0
_REQUEST_TIMEOUT_S = 30.0
_START_RETRY_S = 60.0
_ACK_EVERY = 200
_ACK_INTERVAL_S = 1.0


class HostEndpoint(Protocol):
    @property
    def url(self) -> str: ...

    @property
    def token(self) -> str: ...


NoteSink = Callable[[str, Any], None]
RequestHandler = Callable[[str, Any], Awaitable[Any]]


@dataclass
class CliSession:
    thread_id: UUID
    agent_session_id: str | None = None
    bridge_instance: str | None = None
    acked_seq: int = 0

    def knows(self, bridge_instance: str | None = None) -> bool:
        if not self.bridge_instance:
            return False
        return bridge_instance is None or bridge_instance == self.bridge_instance

    def rebind(self, bridge_instance: str) -> None:
        self.bridge_instance, self.acked_seq = bridge_instance, 0


class CliSessionStore(Protocol):
    async def remember(self, thread_id: UUID, agent_session_id: str) -> None: ...

    async def save_progress(self, thread_id: UUID, *, instance: str, acked_seq: int) -> None: ...


class DbCliSessions:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def remember(self, thread_id: UUID, agent_session_id: str) -> None:
        async with self._sessionmaker() as session:
            await CliSessionRepository(session).remember(thread_id, agent_session_id)
            await session.commit()

    async def save_progress(self, thread_id: UUID, *, instance: str, acked_seq: int) -> None:
        async with self._sessionmaker() as session:
            await CliSessionRepository(session).save_progress(
                thread_id, instance=instance, acked_seq=acked_seq
            )
            await session.commit()


class TurnInbox:
    def __init__(self, last_seq: int = 0) -> None:
        self.last_seq = last_seq
        self._acked = last_seq
        self._acked_at = 0.0

    def accept(self, params: Any) -> bool:
        if not isinstance(params, dict):
            return False
        seq = params.get("seq")
        if isinstance(seq, int):
            if seq <= self.last_seq:
                return False
            self.last_seq = seq
        return True

    async def ack(self, client: HostClient, *, force: bool = False) -> bool:
        if self.last_seq <= self._acked or client.closed:
            return False
        now = asyncio.get_running_loop().time()
        due = self.last_seq - self._acked >= _ACK_EVERY or now - self._acked_at >= _ACK_INTERVAL_S
        if not (force or due):
            return False
        try:
            await client.notify(methods.SESSION_ACK, {"seq": self.last_seq})
        except ChannelClosed:
            return False
        self._acked, self._acked_at = self.last_seq, now
        return True


class ReconnectPolicy:
    MAX_DELAY_S = 30.0

    @staticmethod
    def refuse(close_code: int | None) -> str | None:
        if close_code == CloseCode.SUPERSEDED:
            return t("cli.superseded")
        if close_code == CloseCode.SESSION_GONE:
            return t("cli.sessionGone")
        if close_code == CloseCode.DEVICE_REJECTED:
            return t("cli.rejected")
        return None

    @classmethod
    def next_delay(cls, previous: float) -> float:
        return min(previous * 2, cls.MAX_DELAY_S)


class SessionLink:
    def __init__(
        self,
        endpoint: HostEndpoint,
        session: CliSession,
        store: CliSessionStore,
        *,
        on_note: NoteSink,
        on_request: RequestHandler,
        connect_timeout_s: float,
    ) -> None:
        self._url = _host_url(endpoint.url)
        self._token = endpoint.token
        self._session = session
        self._store = store
        self._on_note = on_note
        self._on_request = on_request
        self._connect_timeout_s = connect_timeout_s
        self._client: HostClient | None = None
        self.inbox = TurnInbox()
        self._rejection: str | None = None

    @property
    def client(self) -> HostClient:
        assert self._client is not None
        return self._client

    @property
    def closed(self) -> bool:
        return self._client is None or self._client.closed

    async def join(
        self,
        *,
        mcp_servers: list[dict[str, Any]],
        limits: dict[str, float],
        takeover: bool,
        system_prompt_append: str | None = None,
        platform_tools: list[dict[str, Any]] | None = None,
    ) -> list[EventIntent]:
        try:
            await self._connect()
        except HostUnreachable as exc:
            raise TurnAbort(failed("runtime_unreachable", said(exc))) from exc
        session = self._session
        if session.knows():
            assert session.bridge_instance is not None
            try:
                await self._attach(session.bridge_instance, session.acked_seq)
                self.inbox = TurnInbox(session.acked_seq)
                return []
            except HostUnreachable as exc:
                self._raise_if_rejected()
                raise TurnAbort(failed("runtime_unreachable", said(exc))) from exc
            except RpcFault as fault:
                if takeover:
                    raise TurnAbort(failed("bridge_lost", t("cli.bridgeRestarted"))) from fault
                if fault.code != HostErrorCode.SESSION_NOT_OPEN:
                    raise TurnAbort(fault_intent(fault)) from fault
                logger.info("bridge 不认识这个会话了（%s），改为 session.open", fault.data)
        return await self._open(mcp_servers, limits, system_prompt_append, platform_tools)

    async def _open(
        self,
        mcp_servers: list[dict[str, Any]],
        limits: dict[str, float],
        system_prompt_append: str | None = None,
        platform_tools: list[dict[str, Any]] | None = None,
    ) -> list[EventIntent]:
        existing = self._session.agent_session_id
        params: dict[str, Any] = {"mcpServers": mcp_servers, "defaults": limits}
        if system_prompt_append:
            params["systemPromptAppend"] = system_prompt_append
        if platform_tools:
            params["platformTools"] = platform_tools
        if existing:
            params["resume"] = {"agentSessionId": existing, "replay": "none"}
        try:
            opened = await self.client.request(
                methods.SESSION_OPEN, params, timeout=_OPEN_TIMEOUT_S
            )
        except RpcFault as fault:
            data = fault.data if isinstance(fault.data, dict) else {}
            if fault.code == HostErrorCode.SESSION_ALREADY_OPEN and data.get("bridgeInstance"):
                instance = str(data["bridgeInstance"])
                try:
                    await self._attach(instance, 0)
                except (RpcFault, HostUnreachable) as exc:
                    self._raise_if_rejected()
                    raise TurnAbort(
                        failed("runtime_unreachable", t("cli.cantResume", exc=exc))
                    ) from exc
                self._session.rebind(instance)
                self.inbox = TurnInbox()
                return []
            raise TurnAbort(fault_intent(fault)) from fault
        except (ChannelClosed, TimeoutError) as exc:
            self._raise_if_rejected()
            raise TurnAbort(
                failed("runtime_unreachable", t("cli.openFailed", exc=repr(exc)))
            ) from exc

        self._session.rebind(str(opened["bridge"]["instance"]))
        self.inbox = TurnInbox()
        session_id = str(opened.get("agentSessionId", ""))
        if session_id and session_id != existing:
            await self.remember(session_id)
        if existing and not opened.get("resumed"):
            return [
                (
                    EventType.SESSION_LOST,
                    {"reason": t("cli.newSession")},
                )
            ]
        return []

    async def _attach(self, instance: str, last_seq: int) -> dict[str, Any]:
        try:
            result = await self.client.request(
                methods.SESSION_ATTACH,
                {"bridgeInstance": instance, "lastSeq": last_seq},
                timeout=_REQUEST_TIMEOUT_S,
            )
        except (ChannelClosed, TimeoutError) as exc:
            raise HostUnreachable(t("cli.attachFailed", exc=repr(exc))) from exc
        if result.get("gaps"):
            logger.warning("bridge 的补发缓冲溢出过，缺失区间 %s", result["gaps"])
        return result

    async def remember(self, agent_session_id: str) -> None:
        self._session.agent_session_id = agent_session_id
        await self._store.remember(self._session.thread_id, agent_session_id)

    async def start_turn(self, turn_id: str, prompt: str, mode: str | None) -> None:
        params: dict[str, Any] = {"turnId": turn_id, "prompt": [{"type": "text", "text": prompt}]}
        if mode is not None:
            params["mode"] = mode
        loop = asyncio.get_running_loop()
        until = loop.time() + _START_RETRY_S
        cancelled_other: set[str] = set()
        while True:
            try:
                await self.client.request(methods.TURN_START, params, timeout=_REQUEST_TIMEOUT_S)
                return
            except RpcFault as fault:
                data = fault.data if isinstance(fault.data, dict) else {}
                retry = (
                    fault.code == HostErrorCode.SESSION_NOT_OPEN
                    and data.get("cause") == "recovering"
                ) or fault.code == HostErrorCode.TURN_BUSY
                if not retry or loop.time() > until:
                    raise TurnAbort(fault_intent(fault)) from fault
                other = data.get("turnId")
                if fault.code == HostErrorCode.TURN_BUSY and other and other not in cancelled_other:
                    cancelled_other.add(other)
                    logger.warning("bridge 上还有进行中的一轮 %s，先取消它", other)
                    await self.cancel_turn(other)
                await asyncio.sleep(1.0)
            except (ChannelClosed, TimeoutError) as exc:
                self._raise_if_rejected()
                raise TurnAbort(
                    failed("runtime_unreachable", t("cli.turnFailed", exc=repr(exc)))
                ) from exc

    async def cancel_turn(self, turn_id: str) -> None:
        with contextlib.suppress(RpcFault, ChannelClosed, TimeoutError):
            await self.client.request(
                methods.TURN_CANCEL, {"turnId": turn_id}, timeout=_REQUEST_TIMEOUT_S
            )

    async def acknowledge(self, *, force: bool = False) -> None:
        if self._client is None or not await self.inbox.ack(self._client, force=force):
            return
        await self.save_progress()

    async def save_progress(self) -> None:
        session = self._session
        if not session.bridge_instance:
            return
        session.acked_seq = self.inbox.last_seq
        try:
            await self._store.save_progress(
                session.thread_id, instance=session.bridge_instance, acked_seq=session.acked_seq
            )
        except Exception:
            logger.warning("cli_session 的进度写库失败 thread=%s", session.thread_id, exc_info=True)

    async def reconnect(
        self,
        reach: Callable[[], Awaitable[HostEndpoint]],
        cancelled: Callable[[], Awaitable[bool]],
    ) -> bool:
        code = self._client.close_code if self._client is not None else None
        self._raise_if_rejected()
        if (why := ReconnectPolicy.refuse(code)) is not None:
            raise TurnAbort(failed("runtime_unreachable", t("cli.bridgeClosed", why=why)))
        instance = self._session.bridge_instance
        assert instance is not None
        delay = 0.5
        logger.warning("与 bridge 的连接断开（%s），重连中", code)
        while True:
            if await cancelled():
                logger.info("断线期间收到取消，不再重连")
                return False
            try:
                endpoint = await reach()
                self._url, self._token = _host_url(endpoint.url), endpoint.token
                await self._connect()
                result = await self._attach(instance, self.inbox.last_seq)
                logger.info("已重新接上 bridge（state=%s）", result.get("state"))
                return True
            except HostUnreachable as exc:
                self._raise_if_rejected()
                logger.warning("重连 bridge 失败，%.1fs 后重试：%s", delay, exc)
                await asyncio.sleep(delay * random.uniform(0.8, 1.2))
                delay = ReconnectPolicy.next_delay(delay)
            except RpcFault as fault:
                data = fault.data if isinstance(fault.data, dict) else {}
                if data.get("cause") == "bridge_restarted":
                    raise TurnAbort(failed("bridge_lost", t("cli.bridgeRestarted"))) from fault
                raise TurnAbort(fault_intent(fault)) from fault
            except Exception as exc:
                logger.warning("重连 bridge 失败，%.1fs 后重试：%s", delay, exc)
                await asyncio.sleep(delay * random.uniform(0.8, 1.2))
                delay = ReconnectPolicy.next_delay(delay)

    async def _connect(self) -> None:
        await self.close()

        async def on_notification(method: str, params: Any) -> None:
            if method == methods.DEVICE_REJECTED:
                message = heard(params, "message") if isinstance(params, dict) else ""
                self._rejection = message or t("cli.chatRejected")
                return
            self._on_note(method, params)

        client = HostClient(
            self._url,
            token=self._token,
            session_id=str(self._session.thread_id),
            on_notification=on_notification,
            on_request=self._on_request,
            connect_timeout_s=self._connect_timeout_s,
        )
        await client.__aenter__()
        self._client = client

    async def close(self) -> None:
        if self._client is not None:
            client, self._client = self._client, None
            await client.__aexit__(None, None, None)

    def _raise_if_rejected(self) -> None:
        client = self._client
        if self._rejection is None and (
            client is None or client.close_code != CloseCode.DEVICE_REJECTED
        ):
            return
        raise TurnAbort(failed("device_rejected", self._rejection or t("cli.chatRejected")))


def _host_url(url: str) -> str:
    return url.rstrip("/") + "/host" if urlparse(url).path in ("", "/") else url
