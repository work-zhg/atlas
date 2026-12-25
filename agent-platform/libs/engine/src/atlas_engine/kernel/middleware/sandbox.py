from typing import TYPE_CHECKING, Any

from langchain.agents.middleware.types import AgentMiddleware
from langchain.tools import ToolRuntime
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from atlas_engine.contracts import ExecuteArtifact, SandboxUnavailable

if TYPE_CHECKING:
    from atlas_engine.contracts import ExecuteResponse, SandboxProtocol

__all__ = ["EXECUTE_TOOL_DESCRIPTION", "SandboxMiddleware"]

DEFAULT_MAX_EXECUTE_TIMEOUT = 3600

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


class ExecuteSchema(BaseModel):
    command: str = Field(description="Shell command to run.")
    timeout: int | None = Field(
        default=None,
        description="Per-command timeout in seconds. Omit for no limit.",
    )


def _format_output(output: str, exit_code: int | None, *, truncated: bool) -> str:
    parts = [output]
    if exit_code is not None:
        parts.append(f"\n[Command {'succeeded' if exit_code == 0 else 'failed'} with exit code {exit_code}]")
    if truncated:
        parts.append("\n[Output was truncated due to size limits]")
    return "".join(parts)


def _artifact(response: "ExecuteResponse") -> "ExecuteArtifact":
    artifact: ExecuteArtifact = {}
    if response.exit_code is not None:
        artifact["exit_code"] = response.exit_code
    if response.rebuilt:
        artifact["sandbox_rebuilt"] = True
    return artifact


def _err(
    message: str, tool_call_id: str | None, artifact: "ExecuteArtifact | None" = None
) -> ToolMessage:
    return ToolMessage(
        content=message,
        name="execute",
        tool_call_id=tool_call_id,
        status="error",
        artifact=artifact,
    )


def _unavailable(exc: SandboxUnavailable, tool_call_id: str | None) -> ToolMessage:
    return _err(f"Error: Sandbox unavailable. {exc}", tool_call_id, {"sandbox_error": exc.kind})


class SandboxMiddleware(AgentMiddleware):
    def __init__(
        self,
        *,
        sandbox: "SandboxProtocol",
        max_execute_timeout: int = DEFAULT_MAX_EXECUTE_TIMEOUT,
        tool_description: str | None = None,
        system_prompt: str | None = None,
    ) -> None:
        if max_execute_timeout <= 0:
            msg = f"max_execute_timeout must be positive, got {max_execute_timeout}"
            raise ValueError(msg)
        super().__init__()
        self._sandbox = sandbox
        self._max_execute_timeout = max_execute_timeout
        self._description = tool_description or EXECUTE_TOOL_DESCRIPTION
        self.system_prompt = system_prompt
        self.tools: list[BaseTool] = [self._create_execute_tool()]

    def _check_timeout(self, timeout: int | None, tool_call_id: str | None) -> ToolMessage | None:
        if timeout is None:
            return None
        if timeout < 0:
            return _err(f"Error: timeout must be non-negative, got {timeout}.", tool_call_id)
        if timeout > self._max_execute_timeout:
            return _err(
                f"Error: timeout {timeout}s exceeds maximum allowed "
                f"({self._max_execute_timeout}s).",
                tool_call_id,
            )
        return None

    def _create_execute_tool(self) -> BaseTool:
        sandbox = self._sandbox

        def sync_execute(
            command: str,
            runtime: ToolRuntime[None, Any],
            timeout: int | None = None,
        ) -> ToolMessage:
            if (bad := self._check_timeout(timeout, runtime.tool_call_id)) is not None:
                return bad
            try:
                response = sandbox.execute(command, timeout=timeout)
            except SandboxUnavailable as exc:
                return _unavailable(exc, runtime.tool_call_id)
            except NotImplementedError as exc:
                return _err(f"Error: Execution not available. {exc}", runtime.tool_call_id)
            except ValueError as exc:
                return _err(f"Error: Invalid parameter. {exc}", runtime.tool_call_id)
            return ToolMessage(
                content=_format_output(
                    response.output, response.exit_code, truncated=response.truncated
                ),
                name="execute",
                tool_call_id=runtime.tool_call_id,
                artifact=_artifact(response),
                status="success",
            )

        async def async_execute(
            command: str,
            runtime: ToolRuntime[None, Any],
            timeout: int | None = None,  # noqa: ASYNC109
        ) -> ToolMessage:
            if (bad := self._check_timeout(timeout, runtime.tool_call_id)) is not None:
                return bad
            try:
                response = await sandbox.aexecute(
                    command, timeout=timeout, exec_id=runtime.tool_call_id
                )
            except SandboxUnavailable as exc:
                return _unavailable(exc, runtime.tool_call_id)
            except NotImplementedError as exc:
                return _err(f"Error: Execution not available. {exc}", runtime.tool_call_id)
            except ValueError as exc:
                return _err(f"Error: Invalid parameter. {exc}", runtime.tool_call_id)
            return ToolMessage(
                content=_format_output(
                    response.output, response.exit_code, truncated=response.truncated
                ),
                name="execute",
                tool_call_id=runtime.tool_call_id,
                artifact=_artifact(response),
                status="success",
            )

        return StructuredTool.from_function(
            name="execute",
            description=self._description,
            func=sync_execute,
            coroutine=async_execute,
            infer_schema=False,
            args_schema=ExecuteSchema,
        )
