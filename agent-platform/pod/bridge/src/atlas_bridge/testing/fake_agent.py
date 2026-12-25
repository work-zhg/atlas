from __future__ import annotations

import asyncio
import itertools
import json
import os
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from atlas_jsonrpc import ErrorCode, MessageChannel, RpcEndpoint, RpcFault

__all__ = ["FakeAgent", "Script"]

DEFAULT_CAPS: dict[str, Any] = {
    "loadSession": True,
    "sessionCapabilities": {"resume": {}, "close": {}},
    "mcpCapabilities": {"http": True, "sse": False},
    "promptCapabilities": {"embeddedContext": True},
}


@dataclass
class Script:
    protocol_version: int = 1
    capabilities: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_CAPS))
    updates_per_turn: int = 2
    ask_permission: bool = False
    on_prompt: Literal["complete", "silent", "crash", "error", "no_stop_reason"] = "complete"
    on_open: Literal["ok", "silent", "crash", "error"] = "ok"
    on_cancel: Literal["confirm", "ignore", "finish", "error"] = "confirm"
    huge_line_bytes: int = 0
    background_updates: int = 0
    stderr_lines: list[str] = field(default_factory=list)
    spawn_child: bool = False
    modes: list[str] = field(default_factory=lambda: ["default", "acceptEdits", "plan", "auto"])
    initial_mode: str = "default"
    mode_fallback: dict[str, str] = field(default_factory=dict)
    set_mode_fails: bool = False

    def to_json(self) -> str:
        return json.dumps(asdict(self))


class FakeAgent:
    def __init__(self, script: Script | None = None, *, exit_on_crash: bool = False) -> None:
        self.script = script or Script()
        self._exit_on_crash = exit_on_crash
        self._sessions = itertools.count(1)
        self._endpoint: RpcEndpoint | None = None
        self._channel: MessageChannel | None = None
        self._cancel = asyncio.Event()
        self.received: list[tuple[str, Any]] = []
        self.history: dict[str, list[str]] = {}
        self.session_mode: dict[str, str] = {}

    async def serve(self, channel: MessageChannel) -> None:
        self._channel = channel
        self._endpoint = RpcEndpoint(
            channel, name="fake-agent", on_request=self._on_request, on_notification=self._on_note
        )
        await self._endpoint.run()

    async def _on_note(self, method: str, params: Any) -> None:
        self.received.append((method, params))
        if method == "session/cancel":
            self._cancel.set()

    async def _on_request(self, method: str, params: Any) -> Any:
        self.received.append((method, params))
        handler = {
            "initialize": self._initialize,
            "session/new": self._new,
            "session/load": self._load,
            "session/resume": self._resume,
            "session/prompt": self._prompt,
            "session/close": self._close,
            "session/set_mode": self._set_mode,
            "_test/env": self._env,
        }.get(method)
        if handler is None:
            raise RpcFault(ErrorCode.METHOD_NOT_FOUND, f"fake agent 不支持 {method}")
        return await handler(params)

    async def _initialize(self, params: Any) -> Any:
        return {
            "protocolVersion": self.script.protocol_version,
            "agentCapabilities": self.script.capabilities,
            "agentInfo": {"name": "fake-agent", "version": "0.0.0"},
            "authMethods": [],
        }

    async def _opening(self) -> None:
        match self.script.on_open:
            case "silent":
                await asyncio.Event().wait()
            case "crash":
                await self._crash()
            case "error":
                raise RpcFault(ErrorCode.INTERNAL_ERROR, "fake agent 打不开会话")

    async def _new(self, params: Any) -> Any:
        await self._opening()
        session_id = f"fake-{os.getpid()}-{next(self._sessions)}"
        self.history[session_id] = []
        asyncio.create_task(self._background(session_id))  # noqa: RUF006
        return {"sessionId": session_id, **self._modes_of(session_id)}

    async def _load(self, params: Any) -> Any:
        await self._opening()
        session_id = params["sessionId"]
        if session_id not in self.history:
            raise RpcFault(-32002, "会话不存在")
        for text in self.history[session_id]:
            await self._update(session_id, "user_message_chunk", text)
            await self._update(session_id, "agent_message_chunk", f"答复：{text}")
        return self._modes_of(session_id)

    async def _resume(self, params: Any) -> Any:
        await self._opening()
        if params["sessionId"] not in self.history:
            raise RpcFault(-32002, "会话不存在")
        return self._modes_of(params["sessionId"])

    def _modes_of(self, session_id: str) -> dict[str, Any]:
        if not self.script.modes:
            return {}
        self.session_mode[session_id] = self.script.initial_mode
        return {
            "modes": {
                "currentModeId": self.script.initial_mode,
                "availableModes": [{"id": m, "name": m} for m in self.script.modes],
            }
        }

    async def _set_mode(self, params: Any) -> Any:
        session_id, mode = params["sessionId"], params["modeId"]
        if self.script.set_mode_fails or mode not in self.script.modes:
            raise RpcFault(ErrorCode.INVALID_PARAMS, f"Mode {mode} is not available")
        effective = self.script.mode_fallback.get(mode, mode)
        self.session_mode[session_id] = effective
        if effective != mode:
            await self._notify(
                session_id, {"sessionUpdate": "current_mode_update", "currentModeId": effective}
            )
        return {}

    async def _close(self, params: Any) -> Any:
        self._cancel.set()
        return {}

    async def _env(self, params: Any) -> Any:
        return {"keys": sorted(os.environ)}

    async def _prompt(self, params: Any) -> Any:
        try:
            return await self._run_prompt(params)
        finally:
            self._cancel.clear()

    async def _run_prompt(self, params: Any) -> Any:
        session_id = params["sessionId"]
        text = "".join(b.get("text", "") for b in params.get("prompt", []) if isinstance(b, dict))
        self.history.setdefault(session_id, []).append(text)
        script = self.script

        if script.on_prompt == "crash":
            await self._crash()
        if script.on_prompt == "error":
            raise RpcFault(ErrorCode.INTERNAL_ERROR, "fake agent 出错了")
        for i in range(script.updates_per_turn):
            await self._update(session_id, "agent_message_chunk", f"第 {i + 1} 段")
        if script.huge_line_bytes:
            await self._huge_line(session_id, script.huge_line_bytes)
        if script.ask_permission:
            granted = await self._ask(session_id)
            if granted is None:
                return await self._settle_cancel()
        if script.on_prompt == "silent":
            await self._cancel.wait()
            return await self._settle_cancel()
        if self._cancel.is_set():
            return await self._settle_cancel()
        if script.on_prompt == "no_stop_reason":
            return {}
        return {"stopReason": "end_turn"}

    async def _settle_cancel(self) -> Any:
        match self.script.on_cancel:
            case "confirm":
                return {"stopReason": "cancelled"}
            case "finish":
                return {"stopReason": "end_turn"}
            case "error":
                raise RpcFault(ErrorCode.INTERNAL_ERROR, "aborted")
            case "ignore":
                await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async def _ask(self, session_id: str) -> bool | None:
        assert self._endpoint is not None
        tool = {"toolCallId": "call-1", "title": "写入 /workspace/a.txt", "kind": "edit"}
        await self._notify(session_id, {"sessionUpdate": "tool_call", **tool, "status": "pending"})
        result = await self._endpoint.request(
            "session/request_permission",
            {
                "sessionId": session_id,
                "toolCall": {"toolCallId": "call-1", "title": tool["title"], "kind": "edit"},
                "options": [
                    {"optionId": "allow", "name": "允许", "kind": "allow_once"},
                    {"optionId": "reject", "name": "拒绝", "kind": "reject_once"},
                ],
            },
            timeout=None,
        )
        outcome = result.get("outcome", {})
        if outcome.get("outcome") == "cancelled":
            return None
        granted = outcome.get("optionId") == "allow"
        status = "completed" if granted else "failed"
        await self._notify(
            session_id,
            {"sessionUpdate": "tool_call_update", "toolCallId": "call-1", "status": status},
        )
        return granted

    async def _update(self, session_id: str, kind: str, text: str) -> None:
        await self._notify(
            session_id, {"sessionUpdate": kind, "content": {"type": "text", "text": text}}
        )

    async def _notify(self, session_id: str, update: dict[str, Any]) -> None:
        assert self._endpoint is not None
        await self._endpoint.notify("session/update", {"sessionId": session_id, "update": update})

    async def _huge_line(self, session_id: str, size: int) -> None:
        assert self._channel is not None
        filler = "x" * size
        frame = {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": filler},
                },
            },
        }
        await self._channel.send(json.dumps(frame))

    async def _background(self, session_id: str) -> None:
        for i in range(self.script.background_updates):
            await asyncio.sleep(0.01)
            await self._update(session_id, "agent_message_chunk", f"后台 {i + 1}")

    async def _crash(self) -> None:
        if self._exit_on_crash:
            os._exit(3)
        assert self._channel is not None
        close = getattr(self._channel, "close", None)
        if close is not None:
            close()
        await asyncio.Event().wait()


async def _main(script: Script) -> None:
    from .stdio import StdioChannel

    for line in script.stderr_lines:
        print(line, file=sys.stderr, flush=True)
    if script.spawn_child:
        child = subprocess.Popen(["sleep", "300"])
        print(f"child-pid={child.pid}", file=sys.stderr, flush=True)
    channel = await StdioChannel.open()
    await FakeAgent(script, exit_on_crash=True).serve(channel)


if __name__ == "__main__":
    raw = sys.argv[1] if len(sys.argv) > 1 else "{}"
    asyncio.run(_main(Script(**json.loads(raw))))
