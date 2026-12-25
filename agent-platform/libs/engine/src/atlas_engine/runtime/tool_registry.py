from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from atlas_engine.contracts import ToolEffect
from atlas_engine.contracts.tool_names import (
    ASK_USER_QUESTION,
    CHART_TOOL,
    INSPECT_SCREENSHOT,
    RENDER_CHART,
    SUBAGENT_TOOL,
)

if TYPE_CHECKING:
    from atlas_engine.contracts.spec import AgentSpec
    from atlas_engine.contracts.tools import ToolSpec
    from atlas_engine.kernel.middleware.filesystem import FsToolName

MCP_PREFIX = "mcp:"


TODO_TOOL = "write_todos"
FILESYSTEM_TOOL = "filesystem"
BASH_TOOL = "bash"
MEMORY_TOOL = "memory"
ASK_USER_TOOL = ASK_USER_QUESTION


def _todo_middleware() -> Any:
    from atlas_engine.kernel.middleware.todo import TodoListMiddleware

    return TodoListMiddleware()


def _todo_reminder() -> Any:
    from atlas_engine.kernel.middleware.todo import todo_reminder

    def source(state: Mapping[str, Any]) -> list[tuple[str, str]]:
        text = todo_reminder(state)
        return [("todo", text)] if text else []

    return source


FS_TOOL_NAMES: tuple[FsToolName, ...] = (
    "read_file",
    "write_file",
    "edit_file",
    "delete",
    "search",
)


@dataclass(frozen=True)
class StepView:
    icon: str
    label: str
    target: tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolDef:
    name: str
    display_name: str
    description: str
    implemented: bool
    icon: str = "wrench"
    steps: Mapping[str, StepView] = field(default_factory=dict)
    uses_workspace: bool = False
    note: str | None = None
    middleware: Callable[[], Any] | None = None
    requires: Callable[[AgentSpec], bool] | None = None
    model_tool_names: tuple[str, ...] = ()
    effects: Mapping[str, ToolEffect] = field(default_factory=dict)
    irreversible: frozenset[str] = frozenset()
    reminder: Callable[[], Any] | None = None
    resumable: bool = False

    def model_names(self) -> tuple[str, ...]:
        return self.model_tool_names or (self.name,)


BUILTIN_TOOLS: tuple[ToolDef, ...] = (
    ToolDef(
        name=BASH_TOOL,
        model_tool_names=("execute",),
        effects={"execute": ToolEffect.EXECUTE},
        resumable=True,
        icon="terminal",
        uses_workspace=True,
        display_name="执行命令",
        description="在隔离的工作环境里运行命令和脚本",
        steps={"execute": StepView("terminal", "运行命令", ("command",))},
        implemented=True,
        note="需要服务端开启沙箱（SANDBOX_ENABLED）",
    ),
    ToolDef(
        name=FILESYSTEM_TOOL,
        model_tool_names=FS_TOOL_NAMES,
        effects={
            "read_file": ToolEffect.READ,
            "search": ToolEffect.READ,
            "write_file": ToolEffect.WRITE,
            "edit_file": ToolEffect.WRITE,
            "delete": ToolEffect.WRITE,
        },
        irreversible=frozenset({"delete"}),
        icon="file",
        uses_workspace=True,
        display_name="读写文件",
        description="读取你上传的文件，把结果保存成文件",
        steps={
            "read_file": StepView("file", "阅读", ("file_path", "path")),
            "write_file": StepView("pencil", "写入", ("file_path", "path")),
            "edit_file": StepView("pencil", "修改", ("file_path", "path")),
            "delete": StepView("trash", "删除", ("path", "file_path")),
            "search": StepView("search", "查找文件", ("pattern", "path")),
        },
        implemented=True,
    ),
    ToolDef(
        name=TODO_TOOL,
        icon="todo",
        display_name="制定计划",
        description="复杂任务先列出步骤，边做边更新进度",
        steps={TODO_TOOL: StepView("todo", "更新计划")},
        implemented=True,
        middleware=_todo_middleware,
        reminder=_todo_reminder,
        effects={TODO_TOOL: ToolEffect.PLAN},
    ),
    ToolDef(
        name=ASK_USER_TOOL,
        icon="help",
        display_name="向你提问",
        description="信息不够时先问清楚再动手",
        steps={ASK_USER_TOOL: StepView("help", "向你提问")},
        implemented=True,
        note="子智能体里不生效；没有人在线回答的场景（纯接口调用）不要勾选",
        effects={ASK_USER_TOOL: ToolEffect.PLAN},
    ),
    ToolDef(
        name=SUBAGENT_TOOL,
        icon="bot",
        display_name="子智能体委派",
        description="把子任务交给专门的子智能体，在独立上下文里执行",
        implemented=True,
        note="需要在下方配置至少一个子智能体，否则勾选无效",
        requires=lambda spec: bool(spec.subagents),
        effects={SUBAGENT_TOOL: ToolEffect.DELEGATE},
    ),
    ToolDef(
        name=MEMORY_TOOL,
        model_tool_names=("save_memory", "forget_memory"),
        icon="bookmark",
        display_name="记忆",
        description="记住你的偏好和背景，下次对话自动带上",
        steps={
            "save_memory": StepView("bookmark", "记住", ("content",)),
            "forget_memory": StepView("bookmark", "忘记"),
            "load_memory": StepView("bookmark", "查看记忆", ("topic",)),
        },
        implemented=True,
        note="需要服务端接入记忆服务（MEMORY_BASE_URL）；子智能体里不生效（只读）",
        effects={
            "save_memory": ToolEffect.PLAN,
            "forget_memory": ToolEffect.PLAN,
            "load_memory": ToolEffect.READ,
        },
    ),
    ToolDef(
        name=CHART_TOOL,
        model_tool_names=(RENDER_CHART,),
        icon="chart",
        display_name="图表",
        description="在对话里画折线图、柱状图、饼图等，数据可以直接给或来自工作区文件",
        steps={RENDER_CHART: StepView("chart", "画图", ("title", "type"))},
        implemented=True,
        note="原生、CLI 智能体都能勾；本机 CLI 只能直接给数据",
        effects={RENDER_CHART: ToolEffect.READ},
    ),
)

_SERVER_TOOL_STEPS: dict[str, StepView] = {
    "knowledge_search": StepView("book", "查找知识库", ("query",)),
    "knowledge_list": StepView("book", "查看知识库目录", ("keyword",)),
    "tool_search": StepView("search", "查找工具", ("query",)),
    INSPECT_SCREENSHOT: StepView("eye", "看截图", ("question",)),
}


class ToolRegistry:
    def __init__(self, tools: Sequence[ToolDef] = BUILTIN_TOOLS) -> None:
        self._tools = tuple(tools)

    def catalog(self) -> tuple[ToolDef, ...]:
        return self._tools

    def filesystem_tools(self, tool_names: Collection[str]) -> list[FsToolName]:
        return list(FS_TOOL_NAMES) if FILESYSTEM_TOOL in tool_names else []

    def uses_workspace(self, tool_names: Iterable[str]) -> bool:
        picked = set(tool_names)
        return any(t.uses_workspace and t.name in picked for t in self._tools)

    def step_views(self) -> dict[str, StepView]:
        out = dict(_SERVER_TOOL_STEPS)
        for tool in self._tools:
            out.update(tool.steps)
        return out

    def effects(self, extra_tools: Iterable[Any] = ()) -> dict[str, ToolEffect]:
        out: dict[str, ToolEffect] = {}
        for tool in self._tools:
            out.update(tool.effects)
        for tool in extra_tools:
            metadata = getattr(tool, "metadata", None) or {}
            read_only = metadata.get("readOnlyHint") is True
            out.setdefault(tool.name, ToolEffect.READ if read_only else ToolEffect.EXTERNAL)
        return out

    def read_only(self, specs: Iterable[ToolSpec] = ()) -> frozenset[str]:
        return frozenset(s.name for s in specs if s.annotations.get("readOnlyHint") is True)

    def irreversible(self) -> frozenset[str]:
        return frozenset().union(*(t.irreversible for t in self._tools))

    def middlewares(self, tool_names: Collection[str]) -> list[Any]:
        out: list[Any] = []
        for tool in self._tools:
            if tool.name in tool_names and tool.middleware is not None:
                out.append(tool.middleware())
        return out

    def resumable(self, tool_name: str) -> bool:
        return any(tool_name in t.model_names() for t in self._tools if t.resumable)

    def reminders(self, tool_names: Collection[str]) -> list[Any]:
        return [
            t.reminder() for t in self._tools if t.name in tool_names and t.reminder is not None
        ]

    def unsupported(self, spec: AgentSpec) -> list[str]:
        by_name = {t.name: t for t in self._tools}
        out: list[str] = []
        for name in spec.tool_names:
            if name.startswith(MCP_PREFIX):
                continue
            tool = by_name.get(name)
            unavailable = tool is None or not tool.implemented
            unmet = tool is not None and tool.requires is not None and not tool.requires(spec)
            if unavailable or unmet:
                out.append(name)
        return sorted(out)


TOOL_REGISTRY = ToolRegistry()
