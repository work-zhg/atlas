from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.mcp_naming import parse_tool_id
from atlas_engine.contracts.tools import ToolResult, ToolSpec

from ...errors import CapabilityUnavailable
from ...i18n import t
from .admission import McpAdmission
from .arguments import argument_problems
from .catalog import McpCatalog, ServerSnapshot, describe_error, root_causes
from .config import client_for
from .gateway import AgentAccess
from .grant import GRANT_HEADER
from .review import ReviewIndex
from .session import SegmentSessions

logger = logging.getLogger(__name__)

ToolCall = Callable[..., Awaitable[ToolResult]]

_RETRY_HINT = "可稍后重试，或换一种方式完成任务。"


class MissingTool(CapabilityUnavailable):
    pass


@dataclass(frozen=True)
class CallContext:
    run_id: UUID
    thread_id: UUID
    user_id: UUID
    auth_uid: UUID | None = None
    grant: str | None = field(default=None, repr=False)


LEGACY_IDENTITY_HEADERS = {"X-Run-Id": "X-Atlas-Run", "X-Thread-Id": "X-Atlas-Thread"}


def subject_label(ctx: CallContext) -> str:
    return "这个智能体"


def identity_headers(ctx: CallContext) -> dict[str, str]:
    headers = {
        "X-Run-Id": str(ctx.run_id),
        "X-Thread-Id": str(ctx.thread_id),
        "X-Uid": str(ctx.user_id),
        "X-Auth-Uid": str(ctx.auth_uid or ctx.user_id),
    }
    headers |= {old: headers[new] for new, old in LEGACY_IDENTITY_HEADERS.items()}
    headers["X-Atlas-User"] = headers["X-Uid"]
    if ctx.grant:
        headers[GRANT_HEADER] = ctx.grant
    return headers


@dataclass
class ResponseWatch:
    auth_status: int | None = None
    session_lost: bool = False

    async def record(self, response: Any) -> None:
        if response.status_code in (401, 403):
            self.auth_status = response.status_code
        elif response.status_code == 404 and "mcp-session-id" in response.request.headers:
            self.session_lost = True

    def clear(self) -> None:
        self.auth_status, self.session_lost = None, False


@dataclass(frozen=True)
class Failure:
    message: str
    retry: str | None = None
    remember: str | None = None


_NO_RETRY = "不要重试。"


def _gateway_reason(roots: list[BaseException]) -> tuple[str, str] | None:
    from mcp.shared.exceptions import MCPError

    for e in roots:
        if isinstance(e, MCPError) and isinstance(e.error.data, dict):
            reason = e.error.data.get("reason")
            if isinstance(reason, str):
                return reason, e.error.message
    return None


@dataclass(frozen=True)
class FailurePolicy:
    server: str
    tool: str
    subject: str
    timeout_s: float

    def classify(
        self, exc: BaseException, *, read_only: bool, watch: ResponseWatch
    ) -> Failure | None:
        import httpx2
        from mcp.shared.exceptions import MCPError

        roots = root_causes(exc)
        if any(isinstance(e, asyncio.CancelledError) for e in roots):
            return None
        if (found := _gateway_reason(roots)) is not None:
            return self._gateway(*found)
        has_mcp_error = any(isinstance(e, MCPError) for e in roots)
        if watch.session_lost and has_mcp_error:
            return Failure(f"MCP 服务 {self.server} 的会话已失效。{_RETRY_HINT}", retry="session")
        if watch.auth_status is not None and has_mcp_error:
            return Failure(
                f"MCP 服务 {self.server} 拒绝了认证（HTTP {watch.auth_status}），"
                f"请告知用户联系管理员检查该服务的凭据。{_NO_RETRY}"
            )
        if all(isinstance(e, TimeoutError) for e in roots):
            if read_only:
                return Failure(
                    f"MCP 服务 {self.server} 调用 {self.tool} 超时（{self.timeout_s:g}s），"
                    "可以稍后重试。"
                )
            return Failure(
                f"MCP 服务 {self.server} 调用 {self.tool} 超时（{self.timeout_s:g}s），"
                "结果未知：可能已经执行，"
                "重试前先确认（例如先查询一下）。"
            )
        if all(isinstance(e, (httpx2.HTTPError, MCPError, TimeoutError, OSError)) for e in roots):
            return Failure(
                f"MCP 服务 {self.server} 暂时不可用（{describe_error(exc)}）。{_RETRY_HINT}"
            )
        return None

    def _gateway(self, reason: str, detail: str) -> Failure:
        match reason:
            case "key_missing" | "key_invalid":
                return Failure(
                    f"{self.subject}的 MCP API Key 已失效或已停用，请告知用户联系 MCP "
                    f"管理员。{_NO_RETRY}",
                    retry="key",
                    remember="run",
                )
            case "grant_invalid":
                return Failure(
                    f"MCP 网关不认这一轮的身份凭据，请告知用户联系平台管理员。{_NO_RETRY}",
                    remember="run",
                )
            case "forbidden":
                return Failure(
                    f"{self.subject}没有被授权使用 MCP 服务 {self.server}，"
                    "请告知用户联系该服务的所有者或"
                    f" MCP 管理员。{_NO_RETRY}",
                    remember="server",
                )
            case "holder_inactive":
                return Failure(
                    f"MCP 网关不让{self.subject}调用工具（{detail}），请告知用户联系企业管理员。"
                    f"{_NO_RETRY}",
                    remember="run",
                )
            case "service_disabled" | "service_not_found":
                return Failure(
                    f"MCP 服务 {self.server} 不存在或已被停用，请告知用户联系 MCP 管理员。"
                    f"{_NO_RETRY}",
                    remember="server",
                )
            case "tool_unknown" | "invalid_params":
                return Failure(
                    f"工具 {self.server}__{self.tool} 暂时不可用（{detail}）。{_NO_RETRY}",
                    remember="tool",
                )
            case "authz_unavailable":
                return Failure(f"MCP 服务 {self.server} 暂时不可用（{detail}）。可以稍后重试。")
            case "upstream_error":
                return Failure(f"MCP 服务 {self.server} 返回了错误（{detail}）。{_RETRY_HINT}")
        return Failure(f"MCP 服务 {self.server} 暂时不可用（{detail}）。{_RETRY_HINT}")


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head, tail = int(limit * 0.7), int(limit * 0.3)
    omitted = len(text) - head - tail
    return f"{text[:head]}\n\n…[结果过长，省略中间 {omitted} 字符]…\n\n{text[-tail:]}"


def _clip_blocks(blocks: Any, limit: int) -> Any:
    if not isinstance(blocks, list):
        return blocks
    return [
        {**b, "text": _clip(b["text"], limit)}
        if b.get("type") == "text" and len(b.get("text", "")) > limit
        else b
        for b in blocks
    ]


@dataclass(frozen=True)
class GuardedCall:
    server: str
    tool: str
    subject: str
    input_schema: dict[str, Any]
    read_only: bool
    timeout_s: float
    max_chars: int
    watch: ResponseWatch
    sessions: SegmentSessions
    client: Any

    async def __call__(self, **arguments: Any) -> ToolResult:
        if known := self.sessions.blocked(self.server, self.tool):
            return ToolResult(content=known, is_error=True)
        if problems := argument_problems(self.input_schema, arguments):
            return ToolResult(
                content=f"参数不合法：{'；'.join(problems)}。请按工具的参数定义改正后再调用。",
                is_error=True,
            )
        for attempt in (1, 2):
            self.watch.clear()
            try:
                async with asyncio.timeout(self.timeout_s):
                    await self.sessions.hold(self.server)
                    async with self.client:
                        result = await self.client.call_tool(
                            self.tool, arguments, raise_on_error=False
                        )
            except BaseException as exc:
                policy = FailurePolicy(self.server, self.tool, self.subject, self.timeout_s)
                failure = policy.classify(exc, read_only=self.read_only, watch=self.watch)
                if failure is None:
                    raise
                if attempt == 1 and await self._recover(failure):
                    continue
                failure = self._settle(failure)
                logger.warning(
                    "MCP 调用失败 server=%s tool=%s：%s",
                    self.server,
                    self.tool,
                    describe_error(exc),
                )
                return ToolResult(content=failure.message, is_error=True)
            return _tool_result(result, self.max_chars)
        raise AssertionError("unreachable")

    async def _recover(self, failure: Failure) -> bool:
        if failure.retry is None:
            return False
        if failure.retry == "key":
            return await self.sessions.refresh_key()
        await self.sessions.reset(self.server)
        return True

    def _settle(self, failure: Failure) -> Failure:
        if failure.remember is not None:
            server = None if failure.remember == "run" else self.server
            self.sessions.block(
                server, self.tool if failure.remember == "tool" else None, failure.message
            )
        return failure


_EMPTY_ERROR = "MCP 工具报告了错误，但没有给出说明。"


def _content_block(block: Any) -> dict[str, Any]:
    from mcp.types import (
        AudioContent,
        BlobResourceContents,
        EmbeddedResource,
        ImageContent,
        ResourceLink,
        TextContent,
        TextResourceContents,
    )

    if isinstance(block, TextContent):
        return {"type": "text", "text": block.text}
    if isinstance(block, ImageContent):
        return {"type": "image", "base64": block.data, "mime_type": block.mime_type}
    if isinstance(block, AudioContent):
        raise NotImplementedError(f"不支持 MCP 的音频结果（{block.mime_type}）")
    if isinstance(block, ResourceLink):
        mime = block.mime_type or None
        kind = "image" if mime and mime.startswith("image/") else "file"
        return {"type": kind, "url": str(block.uri), "mime_type": mime}
    if isinstance(block, EmbeddedResource):
        resource = block.resource
        if isinstance(resource, TextResourceContents):
            return {"type": "text", "text": resource.text}
        if isinstance(resource, BlobResourceContents):
            mime = resource.mime_type or None
            kind = "image" if mime and mime.startswith("image/") else "file"
            return {"type": kind, "base64": resource.blob, "mime_type": mime}
    raise ValueError(f"不认识的 MCP 结果类型：{type(block).__name__}")


def _tool_result(result: Any, max_chars: int) -> ToolResult:
    blocks = [_content_block(b) for b in result.content]
    if result.is_error:
        return ToolResult(
            content=_clip_blocks(blocks or [{"type": "text", "text": _EMPTY_ERROR}], max_chars),
            is_error=True,
        )
    artifact = None
    if result.structured_content is not None:
        artifact = {"structured_content": result.structured_content}
    return ToolResult(content=_clip_blocks(blocks, max_chars), artifact=artifact)


def _normalize_schema(schema: dict[str, Any]) -> dict[str, Any]:
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return dict(schema)
    fixed = dict(properties)
    for name, value in properties.items():
        if not isinstance(value, dict):
            continue
        types = value.get("type")
        is_object = types == "object" or (isinstance(types, list) and "object" in types)
        if (
            is_object
            and not value.get("properties")
            and "additionalProperties" not in value
            and "unevaluatedProperties" not in value
        ):
            fixed[name] = {**value, "additionalProperties": True}
    return {**schema, "properties": fixed}


def wanted_tools(tool_names: list[str] | tuple[str, ...]) -> dict[str, set[str]]:
    wanted: dict[str, set[str]] = {}
    for name in tool_names:
        parsed = parse_tool_id(name)
        if parsed is not None:
            server, tool = parsed
            wanted.setdefault(server, set()).add(tool)
    return wanted


@dataclass(frozen=True)
class NativeMcpTools:
    catalog: McpCatalog
    call_timeout_s: float = 60
    max_result_chars: int = 100_000

    async def tools_for(
        self,
        tool_names: list[str] | tuple[str, ...],
        ctx: CallContext,
        *,
        digests: Mapping[str, str] | None = None,
        drift_policy: str = "warn",
        reviews: ReviewIndex | None = None,
        notices: list[tuple[EventType, dict[str, Any]]] | None = None,
        access: AgentAccess,
        sessions: SegmentSessions,
    ) -> list[ToolSpec]:
        wanted = wanted_tools(tool_names)
        if not wanted:
            return []
        admission = McpAdmission(self.catalog, access, digests or {}, drift_policy, reviews)
        if notices is not None:
            admission.notices = notices
        out: list[Any] = []
        # 逐个：各个 MCP 服务各自组装；这里不发请求，连接在第一次调用时才建
        for server, picked in wanted.items():
            if not admission.serving(server, picked):
                continue
            snap = self.catalog.snapshot(server)
            names = admission.tools(snap, picked)
            out.extend(await self._build(snap, names, ctx, sessions))
        return out

    async def _build(
        self,
        snap: ServerSnapshot,
        names: set[str],
        ctx: CallContext,
        sessions: SegmentSessions,
    ) -> list[ToolSpec]:
        if not names:
            return []
        config = self.catalog.server(snap.server)
        assert config is not None
        missing = sorted(n for n in names if snap.tool(n) is None)
        if missing:
            raise MissingTool(t("mcp.missingTools", server=repr(snap.server), missing=missing))
        unusable = {n: snap.tool(n).issues for n in names if not snap.tool(n).usable}  # type: ignore[union-attr]
        if unusable:
            raise MissingTool(t("mcp.unusableTools", server=repr(snap.server), unusable=unusable))

        timeout_s = config.call_timeout_s or self.call_timeout_s
        watch = ResponseWatch()
        client = client_for(
            config, headers=identity_headers(ctx), on_response=watch.record, auth=sessions.auth
        )
        sessions.register(snap.server, client)
        out: list[ToolSpec] = []
        for name in sorted(names):
            d = snap.tool(name)
            assert d is not None and d.model_name is not None
            call = GuardedCall(
                server=snap.server,
                tool=name,
                subject=subject_label(ctx),
                input_schema=d.input_schema,
                read_only=(d.annotations or {}).get("readOnlyHint") is True,
                timeout_s=timeout_s,
                max_chars=self.max_result_chars,
                watch=watch,
                sessions=sessions,
                client=client,
            )
            out.append(
                ToolSpec(
                    name=d.model_name,
                    description=d.description or "",
                    parameters=_normalize_schema(d.input_schema),
                    call=call.__call__,
                    annotations=dict(d.annotations or {}),
                )
            )
        return out
