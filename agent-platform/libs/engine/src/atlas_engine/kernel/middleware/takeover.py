from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

from langchain.agents.middleware.types import AgentMiddleware
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.types import Command
from pydantic import BaseModel, Field, ValidationError, field_validator

from atlas_engine.contracts import ApprovalGate
from atlas_engine.contracts.tool_names import REQUEST_TAKEOVER
from atlas_engine.kernel.middleware.approval import approval_id_for, run_id_of
from atlas_engine.kernel.middleware.suspension import SuspensionState, release_wait

__all__ = [
    "REQUEST_TAKEOVER",
    "TAKEOVER_DESCRIPTION",
    "TakeoverAsk",
    "TakeoverMiddleware",
    "TakeoverResult",
]

TAKEOVER_DESCRIPTION = """请用户接管浏览器：遇到要用户本人操作的页面（登录、短信验证码、图形验证码、扫码、支付确认）时调用。调用后这一轮会暂停（可能等很久），用户在对话里的实时画面中自己操作，完成后点「交还」，你会收到结果并接着做。

参数：
- reason：给用户看的一句话：为什么要接管、做完点什么。例：「淘宝要登录才能查订单，请在画面里登录，登录完点交还。」
- url：要在接管窗口里打开的地址（http 或 https），通常是当前页面或登录页。

注意：
- 不要自己尝试输入密码、验证码，也不要让用户把密码发给你。
- 用户是在单独的接管窗口里操作的，你自己的页面不会跟着变：交还后先刷新你的页面（快照方式 browser reload，computer use 方式 browser key F5），再看一眼（browser snapshot / browser look），然后继续。不刷新看到的还是接管前的样子（比如仍是登录框、验证页）。
- 用户没有处理：不要再为同一件事请求接管，换一种做法，或告诉用户做不了。
- 单独调用这个工具，不要和其它工具放在同一批。"""

HANDED_BACK = (
    "用户已在浏览器里操作完并交还。用户是在单独的接管窗口里操作的，你自己的页面没有跟着刷新，"
    "还停在接管前的样子：先刷新页面（快照方式 browser reload，computer use 方式 browser key F5），"
    "再看一眼（browser snapshot / browser look），然后继续。"
)
LOGIN_NOT_SAVED = "这次的登录态没能存下来：下次换了沙箱可能要再登录一次。"
DECLINED = "用户没有接管{why}。不要再为同一件事请求接管：换一种做法，或告诉用户这一步做不了。"
EXPIRED = "接管已失效（这一轮已结束或被取消），用户没有处理。"
NO_GATE = "当前不能请用户接管浏览器（没有人在线处理）：换一种做法，或告诉用户这一步要本人操作。"
GATE_FAILED = (
    "接管请求没有送达用户（审批系统故障，不是用户不处理）：请把这个故障如实告诉用户，"
    "不要改用别的方式绕过登录。"
)


class TakeoverAsk(BaseModel):
    """模型的请求。"""

    reason: str = Field(
        min_length=1,
        max_length=300,
        description="给用户看的一句话：为什么要接管、做完点什么",
    )
    url: str = Field(
        min_length=1, max_length=2048, description="要在接管窗口里打开的地址（http 或 https）"
    )

    @field_validator("url")
    @classmethod
    def _http_only(cls, value: str) -> str:
        parts = urlsplit(value.strip())
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("地址只能是 http:// 或 https:// 开头的网址")
        return value.strip()

    @classmethod
    def parse(cls, args: Mapping[str, Any] | None) -> TakeoverAsk:
        return cls.model_validate(dict(args or {}))


class TakeoverResult:
    @staticmethod
    def of(outcome: Mapping[str, Any] | str) -> tuple[str, bool]:
        if isinstance(outcome, str):
            outcome = {"status": outcome}
        status = outcome.get("status")
        note = str(outcome.get("feedback") or "").strip()
        if status == "approved":
            parts = [HANDED_BACK]
            if note:
                parts.append(f"用户的说明：「{note}」")
            login = outcome.get("login")
            if isinstance(login, Mapping) and login.get("saved") is False:
                parts.append(LOGIN_NOT_SAVED)
            return "\n".join(parts), False
        if status == "rejected":
            return DECLINED.format(why=f"，原因：「{note}」" if note else ""), False
        if status == "expired":
            return EXPIRED, True
        return GATE_FAILED, True


def _request_takeover_tool() -> BaseTool:
    def request_takeover(reason: str, url: str) -> str:
        msg = "request_takeover 不会被直接执行：TakeoverMiddleware 在 awrap_tool_call 里接管"
        raise RuntimeError(msg)

    async def arequest_takeover(reason: str, url: str) -> str:
        return request_takeover(reason, url)

    return StructuredTool.from_function(
        name=REQUEST_TAKEOVER,
        func=request_takeover,
        coroutine=arequest_takeover,
        description=TAKEOVER_DESCRIPTION,
        infer_schema=False,
        args_schema=TakeoverAsk,
    )


class TakeoverMiddleware(AgentMiddleware):
    state_schema = SuspensionState

    def __init__(self, *, gate: ApprovalGate | None) -> None:
        super().__init__()
        self._gate = gate
        self.tools = [_request_takeover_tool()]

    async def awrap_tool_call(
        self,
        request: Any,
        handler: Callable[[Any], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        call = request.tool_call or {}
        if call.get("name") != REQUEST_TAKEOVER:
            return await handler(request)
        call_id = str(call.get("id") or "")
        state = getattr(request, "state", None) or {}

        wait = (state.get("waiting_on") or {}).get(call_id)
        if wait is not None:
            token = str(wait.get("token") or "")
            outcome = (state.get("decisions") or {}).get(token)
            if outcome is None:
                return Command(update={"waiting_on": {call_id: wait}})
            return release_wait(self._settle(call_id, token, outcome), call_id)

        try:
            ask = TakeoverAsk.parse(call.get("args"))
        except ValidationError as exc:
            return _message(call_id, f"参数不合法，请按说明修正后重新调用：{_brief(exc)}", True)
        if self._gate is None:
            return _message(call_id, NO_GATE, True)
        args = ask.model_dump()
        approval_id = approval_id_for(run_id_of(request), call_id)
        status = await self._gate.check(
            approval_id=approval_id,
            tool_name=REQUEST_TAKEOVER,
            args=args,
            kind="takeover",
            source="browser",
            reason=ask.reason,
            tool_call_id=call_id,
        )
        if status != "pending":
            return self._settle(call_id, approval_id, {"status": status})

        from langgraph.config import get_stream_writer

        get_stream_writer()(
            {
                "kind": "approval.required",
                "approval_id": approval_id,
                "tool_name": REQUEST_TAKEOVER,
                "tool_call_id": call_id,
                "args": args,
                "reason": ask.reason,
                "approval_kind": "takeover",
                "source": "browser",
                "accepts_feedback": True,
            }
        )
        return Command(
            update={"waiting_on": {call_id: {"reason": "approval", "token": approval_id}}}
        )

    def _settle(
        self, call_id: str, approval_id: str, outcome: Mapping[str, Any] | str
    ) -> ToolMessage:
        from langgraph.config import get_stream_writer

        if isinstance(outcome, str):
            outcome = {"status": outcome}
        text, error = TakeoverResult.of(outcome)
        event: dict[str, Any] = {
            "kind": "takeover.settled",
            "approval_id": approval_id,
            "tool_call_id": call_id,
            "decision": outcome.get("status"),
        }
        if note := str(outcome.get("feedback") or "").strip():
            event["note"] = note
        if isinstance(login := outcome.get("login"), Mapping):
            event["login"] = dict(login)
        get_stream_writer()(event)
        return _message(call_id, text, error)


def _brief(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors()[:3]:
        where = ".".join(str(x) for x in err.get("loc", ()))
        parts.append(f"{where}: {err.get('msg')}" if where else str(err.get("msg")))
    return "；".join(parts)


def _message(call_id: str, text: str, error: bool) -> ToolMessage:
    return ToolMessage(
        content=text,
        tool_call_id=call_id,
        name=REQUEST_TAKEOVER,
        status="error" if error else "success",
    )
