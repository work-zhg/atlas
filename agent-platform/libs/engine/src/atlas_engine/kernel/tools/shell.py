from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, Field

from atlas_engine.contracts.calls import Outcome
from atlas_engine.contracts.permission import ToolEffect
from atlas_engine.contracts.sandbox import (
    ExecuteArtifact,
    ExecuteResponse,
    SandboxProtocol,
    SandboxUnavailable,
)
from atlas_engine.contracts.tools import OnBreak, ToolResult, ToolSpec, current_call

__all__ = ["EXECUTE", "EXECUTE_TOOL_DESCRIPTION", "ShellTool"]

EXECUTE = "execute"
MAX_EXECUTE_TIMEOUT = 3600

EXECUTE_TOOL_DESCRIPTION = """Runs a shell command in an isolated sandbox and returns its output.

Usage:
- The working directory is the session workspace. Relative paths resolve there.
- **Content search lives here.** The `search` tool only matches paths and file
  names — to search inside files use `grep`/`rg` through this tool.
- Prefer `read_file` / `write_file` / `edit_file` over `cat` / `echo >` / `sed -i`:
  they page large files, report errors precisely, and go straight to the
  workspace without spawning a process.
- There is no default time limit. Pass `timeout` (seconds) only for commands that may hang.
"""


class _ExecuteArgs(BaseModel):
    command: str = Field(description="Shell command to run.")
    timeout: int | None = Field(
        default=None,
        description="Per-command timeout in seconds. Omit for no limit.",
    )


def _format_output(output: str, exit_code: int | None, *, truncated: bool) -> str:
    parts = [output]
    if exit_code is not None:
        parts.append(
            f"\n[Command {'succeeded' if exit_code == 0 else 'failed'} with exit code {exit_code}]"
        )
    if truncated:
        parts.append("\n[Output was truncated due to size limits]")
    return "".join(parts)


def _artifact(response: ExecuteResponse) -> ExecuteArtifact:
    artifact: ExecuteArtifact = {}
    if response.exit_code is not None:
        artifact["exit_code"] = response.exit_code
    if response.rebuilt:
        artifact["sandbox_rebuilt"] = True
    return artifact


class ShellTool:
    def __init__(self, sandbox: SandboxProtocol, *, max_timeout: int = MAX_EXECUTE_TIMEOUT) -> None:
        self._sandbox = sandbox
        self._max_timeout = max_timeout

    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=EXECUTE,
            description=EXECUTE_TOOL_DESCRIPTION,
            parameters=_ExecuteArgs,
            call=self.execute,
            effect=ToolEffect.EXECUTE,
            on_break=OnBreak.ATTACH,
            timeout_s=None,
            recover=self._attach,
        )

    async def execute(self, command: str, timeout: int | None = None) -> ToolResult:
        if timeout is not None and not 0 <= timeout <= self._max_timeout:
            text = (
                f"Error: timeout must be between 0 and {self._max_timeout} seconds, got {timeout}."
            )
            return ToolResult(text, outcome=Outcome.NOT_RUN)
        call = current_call()
        try:
            response = await self._sandbox.aexecute(
                command,
                timeout=timeout,
                begin=call.begin if call else None,
                stop=call.stop if call else None,
            )
        except SandboxUnavailable as exc:
            return _unavailable(exc)
        except ValueError as exc:
            return ToolResult(f"Error: Invalid parameter. {exc}", outcome=Outcome.NOT_RUN)
        return _told(response)

    async def _attach(
        self, args: dict[str, Any], mark: Mapping[str, Any] | None
    ) -> ToolResult | None:
        if not mark:
            return None
        call = current_call()
        try:
            response = await self._sandbox.aattach(mark, stop=call.stop if call else None)
        except SandboxUnavailable as exc:
            return _unavailable(exc)
        return _told(response)


def _told(response: ExecuteResponse) -> ToolResult:
    text = _format_output(response.output, response.exit_code, truncated=response.truncated)
    if response.stopped:
        text += "\n[用户点了停止，命令被打断，上面是已有的输出]"
    return ToolResult(text, _artifact(response))


def _unavailable(exc: SandboxUnavailable) -> ToolResult:
    outcome = Outcome.UNKNOWN if exc.kind == "result_unknown" else Outcome.FAILED
    return ToolResult(f"Error: Sandbox unavailable. {exc}", {"sandbox_error": exc.kind}, outcome)
