from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import select

from ..bots import Bot, BotStatus, CredentialVault
from ..channels import (
    ChannelRegistry,
    ChannelUnavailable,
    Credential,
    CredentialRejected,
    RawMessage,
)
from ..notices import BOTS_CHANGED
from .presence import LinkPresence

__all__ = ["LinkKeeper"]

logger = logging.getLogger(__name__)

_RETRY_MIN_S = 1.0
_RETRY_MAX_S = 60.0
_STEADY_S = 60.0
_SAVE_TRIES = 4

type Save = Callable[[UUID, RawMessage], Awaitable[None]]
type Reject = Callable[[UUID, str, str], Awaitable[None]]


@dataclass(frozen=True)
class _Wanted:
    bot_uuid: UUID
    tenant_uuid: UUID
    channel: str
    sealed: str


class LinkKeeper:
    def __init__(
        self,
        sessions: Sessions,
        channels: ChannelRegistry,
        vault: CredentialVault,
        presence: LinkPresence,
        *,
        save: Save,
        reject: Reject,
    ) -> None:
        self._sessions = sessions
        self._channels = channels
        self._vault = vault
        self._presence = presence
        self._save = save
        self._reject = reject
        self._links: dict[_Wanted, asyncio.Task[None]] = {}
        self._saving: set[asyncio.Task[None]] = set()
        self._wake = asyncio.Event()

    def wake(self) -> None:
        self._wake.set()

    async def run_forever(self) -> None:
        while True:
            self._wake.clear()
            try:
                await self.sync()
            except Exception:
                logger.exception("核对该连哪些机器人时出错，稍后再来")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), BOTS_CHANGED.fallback_s)

    async def sync(self) -> None:
        wanted = await self._wanted()
        gone = [w for w in self._links if w not in wanted or self._links[w].done()]
        stopped = [self._links.pop(w) for w in gone]
        for task in stopped:
            task.cancel()
        await asyncio.gather(*stopped, return_exceptions=True)
        fresh = [w for w in wanted if w not in self._links]
        credentials = await self._vault.open_many([w.sealed for w in fresh])
        for w in fresh:
            credential = credentials.get(w.sealed)
            if credential is None:
                logger.warning("机器人 %s 的凭据这会儿解不开，稍后再连", w.bot_uuid)
                continue
            self._links[w] = asyncio.create_task(
                self._keep(w, credential), name=f"link:{w.bot_uuid}"
            )

    async def stop(self) -> None:
        links = list(self._links.values())
        self._links.clear()
        for task in links:
            task.cancel()
        await asyncio.gather(*links, return_exceptions=True)
        await asyncio.gather(*self._saving, return_exceptions=True)

    async def _wanted(self) -> set[_Wanted]:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                rows = await session.execute(
                    select(Bot.bot_uuid, Bot.tenant_uuid, Bot.channel, Bot.credential_kms).where(
                        Bot.status == BotStatus.READY.value,
                        Bot.channel.in_(self._channels.codes("app")),
                    )
                )
                return {_Wanted(*row) for row in rows}

    async def _keep(self, w: _Wanted, credential: Credential) -> None:
        adapter = self._channels.get(w.channel)
        wait = _RETRY_MIN_S

        async def on_message(raw: RawMessage) -> None:
            task = asyncio.create_task(self._store(w, raw))
            self._saving.add(task)
            task.add_done_callback(self._saving.discard)
            await asyncio.shield(task)

        async def on_alive() -> None:
            with contextlib.suppress(Exception):
                await self._presence.mark(w.bot_uuid)

        with TenantScope.enter(w.tenant_uuid):
            while True:
                began = time.monotonic()
                try:
                    await adapter.listen(credential, on_message, on_alive)
                    logger.info("机器人 %s 的连接结束，重新连", w.bot_uuid)
                except CredentialRejected as exc:
                    logger.warning("机器人 %s 的凭据失效：%s", w.bot_uuid, exc)
                    await self._reject(w.bot_uuid, w.sealed, str(exc))
                    return
                except ChannelUnavailable as exc:
                    logger.warning("机器人 %s 断线：%s，%.0f 秒后重连", w.bot_uuid, exc, wait)
                except Exception:
                    logger.exception("机器人 %s 的连接出错，%.0f 秒后重连", w.bot_uuid, wait)
                if time.monotonic() - began >= _STEADY_S:
                    wait = _RETRY_MIN_S
                await asyncio.sleep(wait * random.uniform(0.8, 1.2))
                wait = min(wait * 2, _RETRY_MAX_S)

    async def _store(self, w: _Wanted, raw: RawMessage) -> None:
        for tried in range(1, _SAVE_TRIES + 1):
            try:
                await self._save(w.bot_uuid, raw)
                return
            except Exception:
                if tried == _SAVE_TRIES:
                    raise
                logger.warning("一条消息没存下来，再试（第 %s 次）", tried, exc_info=True)
                await asyncio.sleep(0.3 * tried)
