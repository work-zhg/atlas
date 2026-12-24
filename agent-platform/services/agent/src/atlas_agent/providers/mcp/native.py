"""native agent 的 MCP 工具装配（MCP 详设 §06）。

装配期：从目录缓存构造 ToolSpec，零网络。缺什么明确失败（§13.2）。
MCP 客户端是 FastMCP client：每个 run × server 一个 client，每次调用 `async with client` →
tools/call，结果转成交给模型的 content blocks。

调用期的逻辑分两处：

  ① 传输层        身份请求头（X-Run-Id / X-Thread-Id / X-Uid / X-Auth-Uid，审计用）、身份凭据
                  （grant.py，网关据此给上游写按谁判）和主体 Key（session.KeyAuth）——
                  模型看不到也改不了
  ② 执行函数      本 Run 段记住的「用不了」→ 按参数定义校验参数 → 持有会话（Run 段内复用）
                  → 超时 → 失败转成给模型的工具结果（能修复的自动重试一次）→ 超大文本结果掐头去尾

全部经 MCP 网关：装配时先问网关「这个智能体的 Key 能用哪些服务和工具、Key 是什么」，
没被授权的服务、工具和管理员停用的工具跳过并提示（模型看不见就不会去调）。网关的拒绝带原因
（error.data.reason），据此给模型不同的说明。

engine 不认识 MCP：这里产出的就是普通 ToolSpec（contracts/tools.py），名字已是模型侧名
（server__tool），审批中间件按名字匹配自然生效。原先用 langchain.mcp 的 as_langchain_tool 造
LangChain 工具，2026-11-07 随方案 3 改为直接调 FastMCP：server 不再碰框架类型。
"""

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
    """spec 里勾了某个 MCP 工具，但目标 server 上没有它（或它不可用）。"""


@dataclass(frozen=True)
class CallContext:
    """闭包捕获，不进工具参数 schema —— 与记忆工具的关联主键同一条纪律：
    一旦身份可由模型指定，就是一个冒用他人身份的口子。"""

    run_id: UUID
    thread_id: UUID
    user_id: UUID
    #: 按谁的权限判（X-Auth-Uid）：以 Agent 为权限时是数字员工。None = 同 user_id
    auth_uid: UUID | None = None
    #: 这一轮的身份凭据（grant.identity_grant）：上面几个网关不信，按谁判以它为准。
    #: 没配签名密钥时为 None
    grant: str | None = field(default=None, repr=False)


# ---------------------------------------------------------------- 调用期

#: 改名前的请求头（名字里带应用名，数字员工设计 §7.4）。过渡一个版本新旧都发，下个版本删
LEGACY_IDENTITY_HEADERS = {"X-Run-Id": "X-Atlas-Run", "X-Thread-Id": "X-Atlas-Thread"}


def subject_label(ctx: CallContext) -> str:
    """给模型 / 用户看的「MCP 按谁的权限」：智能体的 Key（与智能体的权限类型无关）。"""
    return "这个智能体"


def identity_headers(ctx: CallContext) -> dict[str, str]:
    """与内网同一套身份头（X-Uid / X-Auth-Uid），外部 MCP 也能知道这一轮按谁的权限。

    ★ 名称不带应用名：应用改名时外部对接方不用跟着改。
    """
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
    """这个 client 的 HTTP 层发生过什么（每次调用前清空）。

    ★ mcp 2.x 把 HTTP 4xx 换成一个不带状态码的 MCPError（"Server returned an error response"），
      状态码只能在 HTTP 层记下：挂成 httpx2 的响应钩子。
      · 401 / 403 且没有网关的拒绝原因：网关前面另有一层拒绝了认证（网关自己的拒绝带原因）
      · 带着会话标识的请求被回 404：会话失效（协议规定的写法，§6.3）
    """

    auth_status: int | None = None
    session_lost: bool = False

    async def record(self, response: Any) -> None:
        if response.status_code in (401, 403):
            self.auth_status = response.status_code
        elif response.status_code == 404 and "mcp-session-id" in response.request.headers:
            self.session_lost = True

    def clear(self) -> None:
        self.auth_status, self.session_lost = None, False


#: 网关的拒绝原因（error.data.reason，atlas_mcpgateway/invocation/rejection.py::Reason）
#: → 给模型的说明与处理方式。retry：能先修复再自动重试一次的；
#: remember：本 Run 段内记住、不再发请求的范围
@dataclass(frozen=True)
class Failure:
    message: str
    retry: str | None = None  # key | session
    remember: str | None = None  # run | server | tool


_NO_RETRY = "不要重试。"


def _gateway_reason(roots: list[BaseException]) -> tuple[str, str] | None:
    """网关的拒绝：JSON-RPC 错误体里的 data.reason（网关回的；上游服务的错误没有它）。"""
    from mcp.shared.exceptions import MCPError

    for e in roots:
        if isinstance(e, MCPError) and isinstance(e.error.data, dict):
            reason = e.error.data.get("reason")
            if isinstance(reason, str):
                return reason, e.error.message
    return None


@dataclass(frozen=True)
class FailurePolicy:
    """失败 → 给模型的说明、能不能先修复、在本段记住的范围。"""

    server: str
    tool: str
    #: 用的是谁的 Key（说明里的主语）
    subject: str
    timeout_s: float

    def classify(
        self, exc: BaseException, *, read_only: bool, watch: ResponseWatch
    ) -> Failure | None:
        """属于传输层 / 网关的异常 → 给模型的说明；其余返回 None（照旧冒泡）。

        ★ 不能写成 except Exception：吞掉 CancelledError 会让取消失效；吞掉编程
          错误会让 bug 伪装成「服务不可用」被模型绕过去，永远不会被发现。
        """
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
            # ★ 超时 = 结果未知（§6.7 ⑫）：有副作用的工具可能已经执行，重试前要先确认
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
        """detail：网关给的说明（error.message）。"""
        match reason:
            case "key_missing" | "key_invalid":
                # ★ 一个 Run 只有一把 Key：取不到新的，这一段里所有 MCP 服务都一样用不了
                return Failure(
                    f"{self.subject}的 MCP API Key 已失效或已停用，请告知用户联系 MCP "
                    f"管理员。{_NO_RETRY}",
                    retry="key",
                    remember="run",
                )
            case "grant_invalid":
                # Atlas 和网关的签名密钥不一致：是部署配置的问题，这一段里哪个服务都一样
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
        # upstream_unavailable，以及以后网关新增的原因：按「暂时不可用」交给模型，不让整轮失败
        return Failure(f"MCP 服务 {self.server} 暂时不可用（{detail}）。{_RETRY_HINT}")


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head, tail = int(limit * 0.7), int(limit * 0.3)
    omitted = len(text) - head - tail
    return f"{text[:head]}\n\n…[结果过长，省略中间 {omitted} 字符]…\n\n{text[-tail:]}"


def _clip_blocks(blocks: Any, limit: int) -> Any:
    """最后一道：上下文管理会外置或截断超长结果，但那是结果整个进了消息之后的事；
    一个返回 5 MB JSON 的调用先在这里裁掉。

    ★ 阈值必须高于上下文管理的外置阈值（context_result_limit_tokens，约 80 000
      字符）：这里在工具内部执行、早于中间件看到结果，阈值更低就会
      抢先裁掉本可完整外置的内容。
    """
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
    """每次调用 MCP 工具的护栏（§6.2、§6.7）：调用失败交给模型，不让整轮失败。

    ★ 自动重试只在确定请求没到后端、原因又能先修复时做，各一次：Key 刚被重置（网关拒绝、
      标明没有转发）、会话失效（协议的「会话不存在」，请求没有被执行）。超时、后端出错一律
      不自动重试：有副作用的工具执行两次，就是两张工单、两封邮件。
    ★ 超时在错误转换里面，否则接不住超时；会话的建立也在超时里面。
    ★ 服务返回的业务错误（isError）不是异常：服务自己的说明原样交给模型，它可以改了再试。
    """

    server: str
    tool: str
    #: 这一轮的权限主体（给模型的说明里用）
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
                    # FastMCP 的客户端可重入：会话已由 sessions 持有，这里只是借用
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
        """能先修复的失败（§6.7 ④ ⑧）：修好了 → True（重试一次）。"""
        if failure.retry is None:
            return False
        if failure.retry == "key":
            return await self.sessions.refresh_key()
        await self.sessions.reset(self.server)
        return True

    def _settle(self, failure: Failure) -> Failure:
        """最终交给模型之前：② ④ ⑤ ⑥ 的结论在本 Run 段内记住，之后不再发请求（§6.7）。"""
        if failure.remember is not None:
            server = None if failure.remember == "run" else self.server
            self.sessions.block(
                server, self.tool if failure.remember == "tool" else None, failure.message
            )
        return failure


#: 服务报了错、却没给内容时交给模型的说明（空的工具结果对有些模型是不稳定的形状）
_EMPTY_ERROR = "MCP 工具报告了错误，但没有给出说明。"


def _content_block(block: Any) -> dict[str, Any]:
    """MCP 的 content block → 交给模型的标准 block（与 langchain-mcp-adapters 的形状一致）。"""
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
    """tools/call 的结果 → ToolResult。structuredContent 只进 artifact，不进模型的上下文。"""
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
    """没写 properties 的对象参数显式标成开放（additionalProperties: true）。

    ★ 不标的话，转成各家模型的工具格式时会被当成「不许有任何字段」的空对象，模型就没法传值。
    """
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


# ---------------------------------------------------------------- 装配


def wanted_tools(tool_names: list[str] | tuple[str, ...]) -> dict[str, set[str]]:
    """spec.tool_names 里的 mcp:* 条目 → {server: {线上名}}。"""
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
    #: 全局默认；McpServerConfig.call_timeout_s 可按 server 覆盖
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
        """按 spec.tool_names 里的 `mcp:*` 条目构造工具。

        缺 server / 缺工具 / 工具不可用 / 缺凭据 —— 一律抛出，冒泡成 run.failed，
        而不是少装几个工具就默默跑（§13.2）。

        「此刻用不了」的**跳过并告知**，Run 照常进行：
          · block 策略下漂移了的定义（notices → mcp.tool_drift）
          · 智能体的 Key 没被授权这个服务 / 工具、Key 停用了、管理员停用了工具
            （notices → mcp.tool_skipped）
        digests: agent 保存时记录的 {spec 标识: digest}；没有记录的工具不比对。
        access: 这个智能体的 Key 能用什么（服务、工具、Key），装配前问过网关
        sessions: 本 Run 段的会话（复用、主体 Key、「用不了」的记忆）；段结束由调用方关闭
        """
        wanted = wanted_tools(tool_names)
        if not wanted:
            return []
        # ★ 先取定义：服务没注册、已停用是配置错误，明确失败（不当成「没权限」跳过）
        snaps = {server: self.catalog.snapshot(server) for server in wanted}
        admission = McpAdmission(
            self.catalog, access, digests or {}, drift_policy, reviews, subject_label(ctx)
        )
        if notices is not None:
            admission.notices = notices
        out: list[Any] = []
        # 逐个：各个 MCP 服务各自组装；这里不发请求，连接在第一次调用时才建
        for server, snap in snaps.items():
            names = admission.tools(snap, wanted[server])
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
            return []  # 全被闸门拦下：不必解析凭据
        config = self.catalog.server(snap.server)
        assert config is not None  # snapshot() 已校验过
        missing = sorted(n for n in names if snap.tool(n) is None)
        if missing:
            raise MissingTool(f"MCP server {snap.server!r} 上不存在工具：{missing}")
        unusable = {n: snap.tool(n).issues for n in names if not snap.tool(n).usable}  # type: ignore[union-attr]
        if unusable:
            raise MissingTool(f"MCP server {snap.server!r} 的工具不可用：{unusable}")

        timeout_s = config.call_timeout_s or self.call_timeout_s
        watch = ResponseWatch()
        # ★ 一个 run × server 一个 client，身份请求头和主体 Key 写在传输层；sessions 持有它，
        #   Run 段内复用一个会话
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
                    # ★ 模型侧名（server__tool）；调用时用线上名（call.tool），两者互不影响
                    name=d.model_name,
                    description=d.description or "",
                    parameters=_normalize_schema(d.input_schema),
                    call=call.__call__,
                    # ★ 审批按 readOnlyHint 判只读（tool_registry.tool_effects），键名按线上的写法；
                    #   值取目录里那份（复核、指纹看的也是它）
                    annotations=dict(d.annotations or {}),
                )
            )
        return out
