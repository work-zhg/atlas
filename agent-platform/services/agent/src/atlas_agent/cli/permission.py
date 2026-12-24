"""permission.ask → 平台审批 → 答复 / 撤回（Bridge 设计 §4.7；代码设计 §11）。

tool.call（CLI 在 bridge 本机 MCP 上调了平台工具 request_takeover）也在这里：请人接管浏览器是审批的
一种（kind = takeover），和权限请求一样在线等、可以被 bridge 撤回（同一个 id 空间），只是没有期限、
结果换成工具结果（TakeoverResult，和原生同一份）。

与 native 汇入**同一张 Approval 表、同一个前端弹窗**。规则（都来自真机上踩过的坑）：
  · 先登记（落库）再发 approval.required —— 事件发出时审批行已在库里，前端刷新核对不会漏
  · 只会选 allow_once；「永远允许」是全局策略，不能从一次弹窗里溜进来
  · 挡下时把**原因**作为 tool.failed 送进事件流 —— CLI 只知道被拒，不知道为什么

等待的上限由 bridge 给出（expiresInS），到点 bridge 自己按拒绝答复 agent 并发 permission.withdraw；
server 收到撤回就把审批行标为 expired，前端的弹窗随之消失。

等决定靠审批组件（收到「审批有结果」的通知马上回库看，平时低频看一眼）—— 原先每秒查一次库，
等一天就是八万多次查询。等待期间 run 标 awaiting_user（状态仍是 running：CLI 和 bridge 都在等）。
等得久了由运行时把这一轮挂起（waits 给出在等什么），有结果后换一段接回来，bridge 补发同一个询问。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar, Protocol
from uuid import UUID, uuid4

from atlas_engine.contracts.approval import approval_id_for
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.tool_names import RENDER_CHART, REQUEST_TAKEOVER
from atlas_engine.runtime import TakeoverAsk, TakeoverResult
from atlas_jsonrpc import current_request_id
from pydantic import ValidationError

__all__ = ["ApprovalPort", "PermissionAsk", "PermissionDesk"]

logger = logging.getLogger(__name__)

Emit = Callable[[EventType, dict[str, Any]], None]

#: 不改任何东西的平台工具（CLI 里的名字 mcp__atlas__<工具>）：CLI 来问权限时直接允许，不弹审批 ——
#: 和原生一样任何模式都放行（c4-model/agent/chart/design-chart.html：画图归「不改东西」）
_READ_ONLY_PLATFORM_TOOLS = frozenset({f"mcp__atlas__{RENDER_CHART}"})


class ApprovalPort(Protocol):
    """平台审批的最小接口。生产实现是审批组件的 OnlineApprovals。"""

    async def check(
        self,
        *,
        approval_id: str,
        tool_name: str,
        args: dict[str, Any],
        tool_call_id: str | None = None,
        kind: str = "tool",
        source: str | None = None,
        reason: str | None = None,
    ) -> str:
        """首次调用即登记；返回 pending / approved / rejected / expired / failed。"""
        ...

    async def outcome(self, approval_id: str) -> dict[str, Any]:
        """有结果之后：status，加上人写的说明（feedback）、登录态存没存下来（login）。"""
        ...

    async def wait(self, approval_id: str) -> str:
        """一直等到这件事有结果，返回状态。"""
        ...

    async def expire(self, approval_id: str) -> None: ...


@dataclass
class _Pending:
    approval_id: str
    call_id: str | None
    withdrawn: asyncio.Event = field(default_factory=asyncio.Event)
    reason: str = ""
    #: 已经登记、正在等人
    waiting: bool = False


@dataclass(frozen=True)
class PermissionAsk:
    """一次权限请求：哪一轮、哪个工具调用、CLI 给出的选项。bridge 的等待期限由 bridge 自己掐。"""

    turn_id: str
    tool_call: dict[str, Any]
    options: tuple[dict[str, Any], ...] = ()

    @classmethod
    def of(cls, params: Mapping[str, Any]) -> PermissionAsk:
        """permission.ask 的 params。"""
        request = params.get("request") or {}
        return cls(
            str(params.get("turnId") or ""),
            request.get("toolCall") or {},
            tuple(o for o in request.get("options") or [] if isinstance(o, dict)),
        )

    @property
    def call_id(self) -> str | None:
        return str(self.tool_call.get("toolCallId") or "") or None

    @property
    def tool_name(self) -> str:
        return str(self.tool_call.get("title") or self.tool_call.get("toolCallId") or "acp_tool")


class OptionPolicy:
    """按审批结果选选项。

    ★ 批准只选「允许一次」，绝不选「永远允许」—— 那是 CLI 侧的全局策略，不能从一次弹窗里溜进来。
    """

    REJECT: ClassVar[dict[str, Any]] = {"reject": True}

    @staticmethod
    def allow_once(ask: PermissionAsk) -> str | None:
        for option in ask.options:
            if option.get("kind") == "allow_once" and option.get("optionId"):
                return str(option["optionId"])
        return None

    @classmethod
    def pick(cls, state: str, ask: PermissionAsk) -> dict[str, Any]:
        """→ PermissionAnswer 的线上形态。拒绝、过期、找不到对应选项都答拒绝。"""
        if state != "approved":
            return dict(cls.REJECT)
        option = cls.allow_once(ask)
        if option is None:
            logger.warning("agent 没有提供 allow_once 选项，按拒绝处理")
            return dict(cls.REJECT)
        return {"optionId": option}


class DenialReporter:
    """被挡下时把原因作为 tool.failed 送进事件流：CLI 只知道被拒、不知道为什么，
    不送用户也看不出来。
    """

    #: 挡下的原因 → 给用户看的话
    REASONS: ClassVar[dict[str, str]] = {
        "rejected": "用户拒绝了这次调用。",
        "expired": "等待人工确认超时，平台按拒绝处理。",
        "failed": "审批系统故障，这次请求**没有任何人看到过** —— 不是用户拒绝。请查服务端日志。",
    }

    @classmethod
    def report(cls, ask: PermissionAsk, state: str) -> tuple[EventType, dict[str, Any]]:
        reason = cls.REASONS.get(state, state)
        return (
            EventType.TOOL_FAILED,
            {
                "call_id": ask.call_id or "",
                "name": ask.tool_name,
                "status": "error",
                "result": reason,
                "result_preview": reason,
            },
        )


class DecisionWaiter:
    """等用户的决定，或被 bridge 撤回。

    等审批那边的唤醒，低频检查兜底（在 ApprovalPort.wait 里）。上限由 bridge 的 expiresInS 负责，
    这里不另设 —— 审批只由人决定。
    """

    def __init__(self, approvals: ApprovalPort) -> None:
        self._approvals = approvals

    async def wait(self, approval_id: str, withdrawn_event: asyncio.Event) -> str:
        """→ 审批的状态；被撤回返回 withdrawn。"""
        withdrawn = asyncio.ensure_future(withdrawn_event.wait())
        decided: asyncio.Future[str] | None = None
        try:
            while True:
                decided = asyncio.ensure_future(self._approvals.wait(approval_id))
                await asyncio.wait({decided, withdrawn}, return_when=asyncio.FIRST_COMPLETED)
                if withdrawn.done():
                    # 标 expired：前端据此关掉弹窗；用户恰好刚做了决定的话以库里为准
                    with contextlib.suppress(Exception):
                        await self._approvals.expire(approval_id)
                    return "withdrawn"
                try:
                    return decided.result()
                except Exception:
                    # 查不到（库抖了）：过一会儿再看，不替用户做决定
                    logger.warning("等审批 %s 的决定时出错", approval_id, exc_info=True)
                    await asyncio.sleep(1.0)
        finally:
            for task in (withdrawn, decided):
                if task is not None and not task.done():
                    task.cancel()


class PermissionDesk:
    def __init__(
        self,
        approvals: ApprovalPort,
        emit: Emit,
        *,
        run_id: UUID | None = None,
        awaiting: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """awaiting：待决的事项变了时调一次，按「还有没有待决的」重算 run 的 awaiting_user。"""
        self._approvals = approvals
        self._waiter = DecisionWaiter(approvals)
        #: 审批 id 由 (run, toolCallId) 派生，和原生一致（kernel 的 approval_id_for）
        self._run_id = run_id
        self._emit = emit
        self._awaiting = awaiting
        #: ask_id（permission.ask 的 JSON-RPC id）→ 等待中的审批
        self._pending: dict[Any, _Pending] = {}
        #: ask_id → approval_id，跨连接保留：断线时处理任务被取消，bridge 重连后以**同一个 id**
        #: 补发这个询问（§7.3）—— 沿用同一条审批，不重复登记、不重复弹窗
        self._approval_ids: dict[Any, str] = {}
        self._tasks: set[asyncio.Task[Any]] = set()

    def waits(self) -> list[dict[str, str]]:
        """正在等人决定的事，写成 run.suspended 的 waiting_on；现在还不能挂起就返回空。

        没有调用 id 的不能挂起：审批 id 是现生成的，换一段接回来就对不上了。
        """
        pending = list(self._pending.values())
        if not all(p.waiting and p.call_id for p in pending):
            return []
        return [
            {"tool_call_id": p.call_id or "", "reason": "approval", "token": p.approval_id}
            for p in pending
        ]

    async def ask(self, ask: PermissionAsk) -> dict[str, Any]:
        """处理一个 permission.ask，返回 PermissionAnswer 的线上形态。"""
        ask_id = current_request_id()
        name, call_id, tool_call = ask.tool_name, ask.call_id, ask.tool_call
        if name in _READ_ONLY_PLATFORM_TOOLS and OptionPolicy.allow_once(ask):
            return OptionPolicy.pick("approved", ask)
        resent = ask_id in self._approval_ids
        approval_id = self._approval_ids.setdefault(ask_id, self._approval_id(call_id))
        pending = _Pending(approval_id, call_id)
        self._pending[ask_id] = pending
        try:
            state = await self._approvals.check(
                approval_id=approval_id, tool_name=name, args=tool_call, tool_call_id=call_id
            )
            await self._sync_awaiting()
            if state == "pending" and not resent:
                # 字段名与 native 逐字对齐 —— 前端 reducer 按字段名取值
                self._emit(
                    EventType.APPROVAL_REQUIRED,
                    {
                        "approval_id": approval_id,
                        "tool_name": name,
                        "args": tool_call,
                        "reason": "CLI 请求执行该工具的权限",
                    },
                )
            if state == "pending":
                pending.waiting = True
                state = await self._waiter.wait(approval_id, pending.withdrawn)
                pending.waiting = False
                await self._sync_awaiting()
        finally:
            self._pending.pop(ask_id, None)

        if state == "withdrawn":
            # bridge 已自行答复 agent（过期按拒绝 / 这一轮已结束），这个响应会被它忽略
            if pending.reason == "expired":
                self._emit(*DenialReporter.report(ask, "expired"))
            return OptionPolicy.pick(state, ask)
        if state != "approved":
            self._emit(*DenialReporter.report(ask, state))
        return OptionPolicy.pick(state, ask)

    # ------------------------------------------------------------------ 平台工具（tool.call）

    async def call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        """处理一个 tool.call，返回 ToolCallResult 的线上形态 {content, isError}。"""
        name = str(params.get("name") or "")
        if name != REQUEST_TAKEOVER:
            return {"content": f"平台没有工具 {name}", "isError": True}
        return await self._request_takeover(params)

    async def _request_takeover(self, params: dict[str, Any]) -> dict[str, Any]:
        """请人接管浏览器：登记（kind = takeover）、出卡片、一直等到人交还或不处理。"""
        try:
            ask = TakeoverAsk.parse(params.get("arguments"))
        except ValidationError as exc:
            reason = "；".join(str(e.get("msg")) for e in exc.errors()[:3])
            return {"content": f"参数不合法，请按说明修正后重新调用：{reason}", "isError": True}
        ask_id = current_request_id()
        call_id = str(params.get("callId") or "") or None
        resent = ask_id in self._approval_ids
        approval_id = self._approval_ids.setdefault(ask_id, self._approval_id(call_id))
        pending = _Pending(approval_id, call_id)
        self._pending[ask_id] = pending
        args = ask.model_dump()
        try:
            state = await self._approvals.check(
                approval_id=approval_id,
                tool_name=REQUEST_TAKEOVER,
                args=args,
                tool_call_id=call_id,
                kind="takeover",
                source="browser",
                reason=ask.reason,
            )
            await self._sync_awaiting()
            if state == "pending" and not resent:
                # 字段与原生的 TakeoverMiddleware 逐字对齐：前端的接管卡片由它驱动
                self._emit(
                    EventType.APPROVAL_REQUIRED,
                    {
                        "approval_id": approval_id,
                        "tool_name": REQUEST_TAKEOVER,
                        "tool_call_id": call_id,
                        "args": args,
                        "reason": ask.reason,
                        "approval_kind": "takeover",
                        "source": "browser",
                        "accepts_feedback": True,
                    },
                )
            if state == "pending":
                pending.waiting = True
                state = await self._waiter.wait(approval_id, pending.withdrawn)
                pending.waiting = False
                await self._sync_awaiting()
        finally:
            self._pending.pop(ask_id, None)
        if state == "withdrawn":
            # bridge 已经给了 CLI 结果（这一轮结束了）：这个响应会被它忽略
            return {"content": "接管已失效", "isError": True}
        outcome = {"status": state}
        if state in ("approved", "rejected"):
            try:
                outcome = await self._approvals.outcome(approval_id)
            except Exception:
                logger.warning("取接管 %s 的结果失败", approval_id, exc_info=True)
        text, error = TakeoverResult.of(outcome)
        settled: dict[str, Any] = {
            "approval_id": approval_id,
            "tool_call_id": call_id,
            "decision": outcome.get("status"),
        }
        if note := str(outcome.get("feedback") or "").strip():
            settled["note"] = note
        if isinstance(login := outcome.get("login"), dict):
            settled["login"] = login
        self._emit(EventType.TAKEOVER_SETTLED, settled)
        return {"content": text, "isError": error}

    def _approval_id(self, call_id: str | None) -> str:
        """★ 由 (run, toolCallId) 派生：bridge 补发同一个请求、换实例接管后重新询问时都落到
        同一行，不会弹出两个窗口（approval 表的唯一键也是这一对）。取不到 toolCallId 才现生成。
        """
        if self._run_id is not None and call_id:
            return approval_id_for(str(self._run_id), call_id)
        return str(uuid4())

    def withdraw(self, ask_id: Any, reason: str) -> None:
        """permission.withdraw：bridge 已经给了 agent 结果，平台这边的审批作废。"""
        pending = self._pending.get(ask_id)
        if pending is None:
            # 处理任务已不在（断线时被取消）：直接作废审批行，前端的弹窗随之消失
            approval_id = self._approval_ids.get(ask_id)
            if approval_id is not None:
                task = asyncio.create_task(self._expire(approval_id))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
            return
        pending.reason = reason
        pending.withdrawn.set()

    async def _expire(self, approval_id: str) -> None:
        with contextlib.suppress(Exception):
            await self._approvals.expire(approval_id)
        await self._sync_awaiting()

    async def _sync_awaiting(self) -> None:
        if self._awaiting is None:
            return
        try:
            await self._awaiting()
        except Exception:
            # 只影响界面上的「需要你处理」，不影响审批本身
            logger.warning("run %s 的 awaiting_user 没写上", self._run_id, exc_info=True)
