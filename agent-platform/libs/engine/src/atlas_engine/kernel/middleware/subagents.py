from collections.abc import Awaitable, Callable, Sequence
from typing import Any, Literal, NotRequired, TypedDict

from langchain.agents.middleware.types import (
    AgentMiddleware,
    ContextT,
    ModelRequest,
    ModelResponse,
    ResponseT,
)
from langchain.tools import BaseTool
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.types import Command
from pydantic import BaseModel, Field

from atlas_engine.contracts import SubAgentSpawner
from atlas_engine.contracts.tool_names import SUBAGENT_TOOL
from atlas_engine.kernel.middleware._utils import append_to_system_message
from atlas_engine.kernel.middleware.suspension import SuspensionState, release_wait

__all__ = [
    "SESSION_TASK_TOOL_DESCRIPTION",
    "SUBAGENT_TOOL",
    "SubAgent",
    "SubAgentMiddleware",
    "TaskToolSchema",
    "task_brief",
]


class SubAgent(TypedDict):
    name: str

    description: str

    system_prompt: NotRequired[str]

    session_mode: NotRequired[Literal["persistent", "ephemeral"]]


class TaskToolSchema(BaseModel):
    description: str = Field(
        description="A short (3-5 word) description of the task, shown to the user as a title."
    )

    prompt: str = Field(
        description=(
            "The complete task brief for the subagent. The subagent has NOT seen this conversation: "
            "this text is the only input it gets. Include every requirement, constraint and piece of "
            "context it needs, and the expected output."
        )
    )

    subagent_type: str = Field(
        description=(
            "The type of subagent to use. Must be one of the available agent types listed in the tool description."
        )
    )

    fresh: bool = Field(
        default=False,
        description=(
            "Only meaningful for [persistent] subagents: start from a clean context "
            "instead of resuming its session. Default false: a persistent subagent "
            "remembers what you asked it before, which is usually what you want. Set true "
            "only when the previous exchange sent it down a wrong path. [ephemeral] "
            "subagents always start fresh, so this flag has no effect on them."
        ),
    )


SESSION_TASK_TOOL_DESCRIPTION = """Delegate a complex, multi-step task to a subagent. It works in its own session with its own context window; only its final report comes back to you.

Available agent types (with session mode) and what they do:
{available_agents}

Session modes:
- [persistent] The subagent keeps one session and **remembers your previous delegations to it**. Refer back to earlier work and supply only what is new. Its session is serial: if you call the same persistent subagent several times in one turn, only one call uses that session; each of the others runs in a temporary session with zero memory of earlier work, so give it a complete brief. Pass fresh=true to discard its session when the previous exchange led it astray.
- [ephemeral] Every call starts a brand-new session with zero context, and nothing is remembered afterwards. You may call the same ephemeral subagent several times in one turn; the calls run in parallel (e.g. investigate several options at once).

Writing the brief — the subagent has not seen this conversation. Brief it like a smart colleague who just walked into the room:
- State the goal and the purpose, so it can calibrate depth ("this feeds a PR description — focus on user-facing changes"; "I need this to plan an implementation — report file paths and signatures").
- Say what you already know or have ruled out, so it does not redo it.
- Be concrete: paths, names, numbers. For a lookup hand over the exact command; for an investigation hand over the question rather than prescribed steps.
- Say whether it should create or modify things, or only research and report.
- Say what shape and length of report you want ("a punch list, under 200 words").
- **Never delegate understanding.** Do not write "based on your findings, fix it" or "implement what the research suggests". Read earlier reports yourself and write a brief that proves you understood: what to change, where, and why.

Usage notes:
- Delegation costs a full agent run. Use it when the task is genuinely multi-step or needs its own context window, not to save a couple of tool calls.
- Different subagents, or the same [ephemeral] subagent, can be called in parallel within one turn.
- The report is not shown to the user; relay what matters yourself.
- The result ends with a <subagent .../> line (status, tokens, tool calls, duration). If the subagent failed or was stopped, its last partial output is included — verify it before relying on it."""  # noqa: E501


def _agents_block(subagents: Sequence[SubAgent]) -> str:
    return "\n".join(
        f"- {s['name']} [{s.get('session_mode') or 'persistent'}]: {s['description']}"
        for s in subagents
    )


def _build_task_tool(subagents: Sequence[SubAgent]) -> BaseTool:
    description = SESSION_TASK_TOOL_DESCRIPTION.format(available_agents=_agents_block(subagents))

    def task(description: str, prompt: str, subagent_type: str, fresh: bool = False) -> str:
        msg = "task 不会被直接执行：SubAgentMiddleware 在 awrap_tool_call 里接管"
        raise RuntimeError(msg)

    async def atask(description: str, prompt: str, subagent_type: str, fresh: bool = False) -> str:
        return task(description, prompt, subagent_type, fresh)

    return StructuredTool.from_function(
        name=SUBAGENT_TOOL,
        func=task,
        coroutine=atask,
        description=description,
        infer_schema=False,
        args_schema=TaskToolSchema,
    )


class SubAgentMiddleware(AgentMiddleware[Any, ContextT, ResponseT]):
    state_schema = SuspensionState

    def __init__(
        self,
        *,
        subagents: Sequence[SubAgent],
        spawner: SubAgentSpawner,
        system_prompt: str | None = None,
    ) -> None:
        super().__init__()
        if not subagents:
            msg = "At least one subagent must be specified"
            raise ValueError(msg)
        if spawner is None:
            msg = "SubAgentMiddleware 需要 SubAgentSpawner —— 图内执行已删除"
            raise ValueError(msg)

        self._spawner = spawner
        self._names = [spec["name"] for spec in subagents]
        self.tools = [_build_task_tool(subagents)]

        self.system_prompt: str | None = None
        if system_prompt is not None:
            self.system_prompt = (
                system_prompt + "\n\nAvailable subagent types:\n\n" + _agents_block(subagents)
            )

    def wrap_model_call(
        self,
        request: ModelRequest[ContextT],
        handler: Callable[[ModelRequest[ContextT]], ModelResponse[ResponseT]],
    ) -> ModelResponse[ResponseT]:
        if self.system_prompt is not None:
            new_system_message = append_to_system_message(
                request.system_message, self.system_prompt
            )
            return handler(request.override(system_message=new_system_message))
        return handler(request)

    async def awrap_model_call(
        self,
        request: ModelRequest[ContextT],
        handler: Callable[[ModelRequest[ContextT]], Awaitable[ModelResponse[ResponseT]]],
    ) -> ModelResponse[ResponseT]:
        if self.system_prompt is not None:
            new_system_message = append_to_system_message(
                request.system_message, self.system_prompt
            )
            return await handler(request.override(system_message=new_system_message))
        return await handler(request)

    async def awrap_tool_call(
        self,
        request: Any,
        handler: Callable[[Any], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        call = request.tool_call or {}
        if call.get("name") != SUBAGENT_TOOL:
            return await handler(request)
        call_id = str(call.get("id") or "")
        state = getattr(request, "state", None) or {}

        wait = (state.get("waiting_on") or {}).get(call_id)
        if wait is not None and wait.get("reason") == "subagent":
            result = (state.get("decisions") or {}).get(wait.get("token", ""))
            if result is None:
                return Command(update={"waiting_on": {call_id: wait}})
            message = ToolMessage(content=result, tool_call_id=call_id, name=SUBAGENT_TOOL)
            return release_wait(message, call_id)

        args = call.get("args") or {}
        name = str(args.get("subagent_type") or "")
        if name not in self._names:
            allowed = ", ".join(f"`{n}`" for n in self._names)
            return _failed(call_id, f"SubAgent {name!r} 不存在，可用的是：{allowed}")
        try:
            sub_run_id = await self._spawner.spawn(
                name,
                task_brief(args),
                fresh=bool(args.get("fresh", False)),
                approval_mode=state.get("approval_mode"),
            )
        except Exception as exc:  # noqa: BLE001
            return _failed(call_id, f"派给 {name} 失败：{exc}")

        return Command(
            update={"waiting_on": {call_id: {"reason": "subagent", "token": str(sub_run_id)}}}
        )


def task_brief(args: dict[str, Any]) -> str:
    return str(args.get("prompt") or args.get("description") or "")


def _failed(call_id: str, text: str) -> ToolMessage:
    return ToolMessage(content=text, tool_call_id=call_id, name=SUBAGENT_TOOL, status="error")
