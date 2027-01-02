from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_engine.contracts import Outcome, ToolEffect
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.mcp_naming import parse_tool_id
from atlas_engine.contracts.tools import NotSent, OnBreak, ToolResult, ToolSpec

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
_CHECK_FIRST = "它可能已经做了：请先查一下现在的状态，确认没有做，再重新开单。"
_REPEATABLE = "不知道做没做成；这个操作重复做也没关系，可以直接再开一次。"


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
    outcome: Outcome = Outcome.FAILED
    sent: bool = True


_NO_RETRY = "不要重试。"


@dataclass(frozen=True)
class GatewayAnswer:
    reason: str
    detail: str
    forwarded: bool

    @classmethod
    def among(cls, roots: list[BaseException]) -> GatewayAnswer | None:
        from mcp.shared.exceptions import MCPError

        for e in roots:
            if isinstance(e, MCPError) and isinstance(e.error.data, dict):
                reason = e.error.data.get("reason")
                if isinstance(reason, str):
                    return cls(reason, e.error.message, bool(e.error.data.get("forwarded")))
        return None


@dataclass(frozen=True)
class FailurePolicy:
    server: str
    tool: str
    subject: str
    on_break: OnBreak
    read_only: bool

    def classify(
        self, exc: BaseException, *, sending: bool, watch: ResponseWatch
    ) -> Failure | None:
        import httpx2
        from mcp.shared.exceptions import MCPError

        roots = root_causes(exc)
        if any(isinstance(e, asyncio.CancelledError) for e in roots):
            return None
        if (answer := GatewayAnswer.among(roots)) is not None:
            return self._gateway(answer)
        has_mcp_error = any(isinstance(e, MCPError) for e in roots)
        if watch.session_lost and has_mcp_error:
            return Failure(f"MCP 服务 {self.server} 的会话已失效。{_RETRY_HINT}", retry="session")
        if watch.auth_status is not None and has_mcp_error:
            return Failure(
                f"MCP 服务 {self.server} 拒绝了认证（HTTP {watch.auth_status}），"
                f"请告知用户联系管理员检查该服务的凭据。{_NO_RETRY}"
            )
        never_sent = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)
        known = (httpx2.HTTPError, MCPError, TimeoutError, OSError)
        if not all(isinstance(e, known) for e in roots):
            return None
        detail = describe_error(exc)
        if not sending or any(isinstance(e, never_sent) for e in roots):
            return self._not_sent(detail)
        return self._no_answer(detail)

    def _not_sent(self, detail: str) -> Failure:
        return Failure(f"MCP 服务 {self.server}：{detail}", sent=False)

    def _no_answer(self, detail: str) -> Failure:
        lead = f"MCP 服务 {self.server} 收到 {self.tool} 以后没有回音（{detail}）。"
        if self.read_only:
            return Failure(lead + _RETRY_HINT, retry="again")
        if self.on_break is OnBreak.RERUN:
            return Failure(lead + _REPEATABLE, outcome=Outcome.UNKNOWN)
        return Failure(lead + _CHECK_FIRST, outcome=Outcome.UNKNOWN)

    def _gateway(self, answer: GatewayAnswer) -> Failure:
        detail = answer.detail
        match answer.reason:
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
            case "tool_unknown":
                return Failure(
                    f"工具 {self.server}__{self.tool} 暂时不可用（{detail}）。{_NO_RETRY}",
                    remember="tool",
                )
            case "invalid_params":
                return Failure(
                    f"参数不合法：{detail}。请按工具的参数定义改正后再调用。",
                    outcome=Outcome.NOT_RUN,
                )
            case "upstream_error":
                return Failure(f"MCP 服务 {self.server} 返回了错误（{detail}）。{_RETRY_HINT}")
        return self._no_answer(detail) if answer.forwarded else self._not_sent(detail)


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
    on_break: OnBreak
    max_chars: int
    watch: ResponseWatch
    sessions: SegmentSessions
    client: Any

    async def __call__(self, **arguments: Any) -> ToolResult:
        if known := self.sessions.blocked(self.server, self.tool):
            return ToolResult(known, outcome=Outcome.NOT_RUN)
        if problems := argument_problems(self.input_schema, arguments):
            return ToolResult(
                f"参数不合法：{'；'.join(problems)}。请按工具的参数定义改正后再调用。",
                outcome=Outcome.NOT_RUN,
            )
        policy = FailurePolicy(
            self.server, self.tool, self.subject, self.on_break, read_only=self.read_only
        )
        for attempt in (1, 2):
            self.watch.clear()
            sending = False
            try:
                await self.sessions.hold(self.server)
                async with self.client:
                    sending = True
                    result = await self.client.call_tool(self.tool, arguments, raise_on_error=False)
            except BaseException as exc:
                failure = policy.classify(exc, sending=sending, watch=self.watch)
                if failure is None:
                    raise
                if not failure.sent:
                    await self.sessions.reset(self.server)
                    raise NotSent(failure.message) from exc
                if attempt == 1 and await self._recover(failure):
                    continue
                self._remember(failure)
                logger.warning(
                    "MCP 调用失败 server=%s tool=%s：%s",
                    self.server,
                    self.tool,
                    describe_error(exc),
                )
                return ToolResult(failure.message, outcome=failure.outcome)
            return _tool_result(result, self.max_chars)
        raise AssertionError("unreachable")

    async def _recover(self, failure: Failure) -> bool:
        if failure.retry is None:
            return False
        if failure.retry == "key":
            return await self.sessions.refresh_key()
        await self.sessions.reset(self.server)
        return True

    def _remember(self, failure: Failure) -> None:
        if failure.remember is not None:
            server = None if failure.remember == "run" else self.server
            self.sessions.block(
                server, self.tool if failure.remember == "tool" else None, failure.message
            )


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
        said = blocks or [{"type": "text", "text": _EMPTY_ERROR}]
        return ToolResult.failed(_clip_blocks(said, max_chars))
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
            hints = d.annotations or {}
            read_only = hints.get("readOnlyHint") is True
            repeatable = read_only or hints.get("idempotentHint") is True
            on_break = OnBreak.RERUN if repeatable else OnBreak.UNKNOWN
            call = GuardedCall(
                server=snap.server,
                tool=name,
                subject=subject_label(ctx),
                input_schema=d.input_schema,
                read_only=read_only,
                on_break=on_break,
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
                    effect=ToolEffect.READ if read_only else ToolEffect.EXTERNAL,
                    on_break=on_break,
                    timeout_s=timeout_s,
                    server=snap.server,
                )
            )
        return out
