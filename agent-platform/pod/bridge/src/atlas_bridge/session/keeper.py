from __future__ import annotations

import asyncio
import logging
from typing import Any

from atlas_host import JsonObject, ResumeSpec
from atlas_jsonrpc import ChannelClosed

from ..cli.client import AcpClient, Negotiated
from ..cli.ports import CliPort
from ..errors import AcpRequestTimeout, AgentRequestFailed
from .modes import ModeGuard
from .resume import OpenMethod, ResumePlanner

__all__ = ["CliKeeper"]

logger = logging.getLogger(__name__)


class CliKeeper:
    def __init__(
        self,
        cli: CliPort,
        modes: ModeGuard,
        *,
        workspace: str,
        open_timeout_s: float,
        request_timeout_s: float,
    ) -> None:
        self._cli = cli
        self._modes = modes
        self._workspace = workspace
        self._open_timeout_s = open_timeout_s
        self._request_timeout_s = request_timeout_s
        self.healthy = True
        self.replaying = False
        self.booted = asyncio.Event()
        self._mcp_servers: list[JsonObject] = []
        self._system_prompt_append: str | None = None

    @property
    def negotiated(self) -> Negotiated:
        return self._cli.negotiated

    @property
    def restarts(self) -> int:
        return self._cli.restarts

    @property
    def client(self) -> AcpClient:
        return self._cli.client

    async def boot(self) -> None:
        try:
            await self._cli.boot()
        finally:
            self.booted.set()

    async def restart(self, cause: str) -> None:
        self.healthy = False
        self.booted.clear()
        try:
            await self._cli.restart(cause)
        finally:
            self.booted.set()

    async def open_session(
        self,
        resume: ResumeSpec | None,
        mcp_servers: list[JsonObject] | None = None,
        system_prompt_append: str | None = None,
    ) -> tuple[str, bool, Any]:
        if mcp_servers is not None:
            self._mcp_servers = mcp_servers
        if system_prompt_append is not None:
            self._system_prompt_append = system_prompt_append
        client = self._cli.client
        mcp = self._mcp_servers
        prompt = self._system_prompt_append
        timeout = self._open_timeout_s
        plan = ResumePlanner.plan(self._cli.negotiated.caps, resume.replay if resume else None)

        if resume is not None and plan.method is not OpenMethod.NEW:
            try:
                if plan.method is OpenMethod.LOAD:
                    self.replaying = True
                    await client.load_session(
                        resume.agent_session_id,
                        self._workspace,
                        mcp,
                        timeout=timeout,
                        system_prompt_append=prompt,
                    )
                else:
                    await client.resume_session(
                        resume.agent_session_id,
                        self._workspace,
                        mcp,
                        timeout=timeout,
                        system_prompt_append=prompt,
                    )
                self._modes.absorb(resume.agent_session_id)
                return resume.agent_session_id, True, plan.replayed
            except AgentRequestFailed as exc:
                logger.warning("恢复会话 %s 失败，改为新建：%s", resume.agent_session_id, exc)
            finally:
                self.replaying = False

        session_id = await client.new_session(
            self._workspace, mcp, timeout=timeout, system_prompt_append=prompt
        )
        self._modes.absorb(session_id)
        return session_id, False, "none"

    async def close_session(self, session_id: str) -> None:
        if not self.healthy or not self._cli.negotiated.caps.close:
            return
        try:
            await self._cli.client.close_session(session_id, timeout=self._request_timeout_s)
        except (AgentRequestFailed, AcpRequestTimeout, ChannelClosed) as exc:
            logger.warning("关闭 agent 会话失败：%s", exc)

    async def shutdown(self) -> None:
        await self._cli.shutdown()
