from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from atlas_acp.v1 import AgentCaps, InitializeResponse, NewSessionResponse, methods
from atlas_jsonrpc import ErrorCode, MessageChannel, RpcEndpoint, RpcFault
from pydantic import ValidationError

from ..errors import AcpRequestTimeout, AgentProtocolError, AgentRequestFailed

__all__ = ["AcpClient", "Negotiated", "SessionModes"]

SUPPORTED_PROTOCOL = 1

UpdateHandler = Callable[[dict[str, Any]], Awaitable[None]]
PermissionHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True, slots=True)
class SessionModes:
    current: str
    available: tuple[str, ...]


def _modes_from(raw: Any) -> SessionModes | None:
    modes = raw.get("modes") if isinstance(raw, dict) else None
    if not isinstance(modes, dict) or not isinstance(modes.get("currentModeId"), str):
        return None
    available = tuple(
        m["id"]
        for m in modes.get("availableModes") or []
        if isinstance(m, dict) and isinstance(m.get("id"), str)
    )
    return SessionModes(current=modes["currentModeId"], available=available)


@dataclass(frozen=True, slots=True)
class Negotiated:
    protocol_version: int
    caps: AgentCaps
    agent_capabilities: dict[str, Any]
    agent_info: dict[str, Any] | None


class AcpClient:
    def __init__(
        self,
        channel: MessageChannel,
        *,
        on_update: UpdateHandler,
        on_permission: PermissionHandler,
        client_name: str = "atlas-bridge",
        client_version: str = "2.0.0",
    ) -> None:
        self._on_update = on_update
        self._on_permission = on_permission
        self._client_info = {"name": client_name, "version": client_version}
        self._endpoint = RpcEndpoint(
            channel,
            name="agent",
            on_request=self._handle_request,
            on_notification=self._handle_notification,
        )
        self._modes: dict[str, SessionModes] = {}

    def modes_of(self, session_id: str) -> SessionModes | None:
        return self._modes.get(session_id)

    def _remember_modes(self, session_id: str, raw: Any) -> None:
        modes = _modes_from(raw)
        if modes is not None:
            self._modes[session_id] = modes

    @property
    def closed(self) -> bool:
        return self._endpoint.closed

    async def run(self) -> None:
        await self._endpoint.run()

    async def initialize(self, *, timeout: float) -> Negotiated:
        raw = await self._request(
            methods.INITIALIZE,
            {
                "protocolVersion": SUPPORTED_PROTOCOL,
                "clientCapabilities": {
                    "fs": {"readTextFile": False, "writeTextFile": False},
                    "terminal": False,
                    "session": {"notices": {}},
                },
                "clientInfo": self._client_info,
            },
            timeout=timeout,
        )
        try:
            resp = InitializeResponse.model_validate(raw)
        except ValidationError as exc:
            raise AgentProtocolError(f"initialize 的响应形状不对：{exc}") from exc
        if resp.protocol_version != SUPPORTED_PROTOCOL:
            raise AgentProtocolError(
                f"agent 协商出 ACP 版本 {resp.protocol_version}，"
                f"本 bridge 只支持 {SUPPORTED_PROTOCOL}"
            )
        raw_caps = raw.get("agentCapabilities") if isinstance(raw, dict) else None
        return Negotiated(
            protocol_version=resp.protocol_version,
            caps=AgentCaps.from_model(resp.agent_capabilities),
            agent_capabilities=raw_caps if isinstance(raw_caps, dict) else {},
            agent_info=raw.get("agentInfo") if isinstance(raw.get("agentInfo"), dict) else None,
        )

    async def new_session(
        self,
        cwd: str,
        mcp_servers: list[dict[str, Any]],
        *,
        timeout: float,
        system_prompt_append: str | None = None,
    ) -> str:
        raw = await self._request(
            methods.SESSION_NEW,
            _with_prompt({"cwd": cwd, "mcpServers": mcp_servers}, system_prompt_append),
            timeout=timeout,
        )
        try:
            session_id = NewSessionResponse.model_validate(raw).session_id
        except ValidationError as exc:
            raise AgentProtocolError(f"session/new 的响应形状不对：{exc}") from exc
        self._remember_modes(session_id, raw)
        return session_id

    async def load_session(
        self,
        session_id: str,
        cwd: str,
        mcp_servers: list[dict[str, Any]],
        *,
        timeout: float,
        system_prompt_append: str | None = None,
    ) -> None:
        raw = await self._request(
            methods.SESSION_LOAD,
            _with_prompt(
                {"sessionId": session_id, "cwd": cwd, "mcpServers": mcp_servers},
                system_prompt_append,
            ),
            timeout=timeout,
        )
        self._remember_modes(session_id, raw)

    async def resume_session(
        self,
        session_id: str,
        cwd: str,
        mcp_servers: list[dict[str, Any]],
        *,
        timeout: float,
        system_prompt_append: str | None = None,
    ) -> None:
        raw = await self._request(
            methods.SESSION_RESUME,
            _with_prompt(
                {"sessionId": session_id, "cwd": cwd, "mcpServers": mcp_servers},
                system_prompt_append,
            ),
            timeout=timeout,
        )
        self._remember_modes(session_id, raw)

    async def start_prompt(
        self, session_id: str, prompt: list[dict[str, Any]], *, trace: str | None = None
    ) -> asyncio.Future[Any]:
        params: dict[str, Any] = {"sessionId": session_id, "prompt": prompt}
        if trace:
            params["_meta"] = {"traceparent": trace}
        return await self._endpoint.start_request(methods.SESSION_PROMPT, params)

    async def cancel(self, session_id: str) -> None:
        await self._endpoint.notify(methods.SESSION_CANCEL, {"sessionId": session_id})

    async def set_mode(self, session_id: str, mode_id: str, *, timeout: float) -> None:
        await self._request(
            methods.SESSION_SET_MODE, {"sessionId": session_id, "modeId": mode_id}, timeout=timeout
        )

    async def close_session(self, session_id: str, *, timeout: float) -> None:
        await self._request(methods.SESSION_CLOSE, {"sessionId": session_id}, timeout=timeout)

    async def _request(self, method: str, params: dict[str, Any], *, timeout: float) -> Any:
        try:
            return await self._endpoint.request(method, params, timeout=timeout)
        except TimeoutError as exc:
            raise AcpRequestTimeout(method, timeout) from exc
        except RpcFault as fault:
            raise AgentRequestFailed(method, fault.to_json()) from fault

    async def _handle_notification(self, method: str, params: Any) -> None:
        if method == methods.SESSION_UPDATE and isinstance(params, dict):
            await self._on_update(params)

    async def _handle_request(self, method: str, params: Any) -> Any:
        if method == methods.SESSION_REQUEST_PERMISSION and isinstance(params, dict):
            return await self._on_permission(params)
        raise RpcFault(ErrorCode.METHOD_NOT_FOUND, f"不支持的方法：{method}")


def _with_prompt(params: dict[str, Any], append: str | None) -> dict[str, Any]:
    if append:
        params["_meta"] = {"systemPrompt": {"append": append}}
    return params
