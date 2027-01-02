from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from atlas_engine.contracts.mcp_naming import MCP_PREFIX
from atlas_engine.contracts.tool_names import (
    ASK_USER_QUESTION,
    CHART_TOOL,
    INSPECT_SCREENSHOT,
    RENDER_CHART,
    SUBAGENT_TOOL,
)
from atlas_engine.i18n import t
from atlas_engine.kernel.tools.files import FILE_TOOLS

if TYPE_CHECKING:
    from atlas_engine.contracts.spec import AgentSpec


TODO_TOOL = "write_todos"
FILESYSTEM_TOOL = "filesystem"
BASH_TOOL = "bash"
MEMORY_TOOL = "memory"
ASK_USER_TOOL = ASK_USER_QUESTION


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
    requires: Callable[[AgentSpec], bool] | None = None
    model_tool_names: tuple[str, ...] = ()
    irreversible: frozenset[str] = frozenset()

    def model_names(self) -> tuple[str, ...]:
        return self.model_tool_names or (self.name,)


BUILTIN_TOOLS: tuple[ToolDef, ...] = (
    ToolDef(
        name=BASH_TOOL,
        model_tool_names=("execute",),
        icon="terminal",
        uses_workspace=True,
        display_name=t("action.execute"),
        description=t("tool.commandAbout"),
        steps={"execute": StepView("terminal", t("step.runCommand"), ("command",))},
        implemented=True,
        note=t("tool.commandNote"),
    ),
    ToolDef(
        name=FILESYSTEM_TOOL,
        model_tool_names=FILE_TOOLS,
        irreversible=frozenset({"delete"}),
        icon="file",
        uses_workspace=True,
        display_name=t("tool.files"),
        description=t("tool.filesAbout"),
        steps={
            "read_file": StepView("file", t("step.read"), ("file_path", "path")),
            "write_file": StepView("pencil", t("step.write"), ("file_path", "path")),
            "edit_file": StepView("pencil", t("step.edit"), ("file_path", "path")),
            "delete": StepView("trash", t("step.delete"), ("path", "file_path")),
            "search": StepView("search", t("step.findFiles"), ("pattern", "path")),
        },
        implemented=True,
    ),
    ToolDef(
        name=TODO_TOOL,
        icon="todo",
        display_name=t("tool.plan"),
        description=t("tool.planAbout"),
        steps={TODO_TOOL: StepView("todo", t("step.updatePlan"))},
        implemented=True,
    ),
    ToolDef(
        name=ASK_USER_TOOL,
        icon="help",
        display_name=t("tool.ask"),
        description=t("tool.askAbout"),
        steps={ASK_USER_TOOL: StepView("help", t("tool.ask"))},
        implemented=True,
        note=t("tool.askNote"),
    ),
    ToolDef(
        name=SUBAGENT_TOOL,
        icon="bot",
        display_name=t("tool.delegate"),
        description=t("tool.delegateAbout"),
        implemented=True,
        note=t("tool.delegateNote"),
        requires=lambda spec: bool(spec.subagents),
        steps={SUBAGENT_TOOL: StepView("bot", t("step.delegate"), ("description",))},
    ),
    ToolDef(
        name=MEMORY_TOOL,
        model_tool_names=("save_memory", "forget_memory"),
        icon="bookmark",
        display_name=t("tool.memory"),
        description=t("tool.memoryAbout"),
        steps={
            "save_memory": StepView("bookmark", t("step.remember"), ("content",)),
            "forget_memory": StepView("bookmark", t("step.forget")),
            "load_memory": StepView("bookmark", t("step.viewMemory"), ("topic",)),
        },
        implemented=True,
        note=t("tool.memoryNote"),
    ),
    ToolDef(
        name=CHART_TOOL,
        model_tool_names=(RENDER_CHART,),
        icon="chart",
        display_name=t("tool.charts"),
        description=t("tool.chartsAbout"),
        steps={RENDER_CHART: StepView("chart", t("step.drawChart"), ("title", "type"))},
        implemented=True,
        note=t("tool.chartsNote"),
    ),
)

_SERVER_TOOL_STEPS: dict[str, StepView] = {
    "knowledge_search": StepView("book", t("step.searchKnowledge"), ("query",)),
    "knowledge_list": StepView("book", t("step.listKnowledge"), ("keyword",)),
    "tool_search": StepView("search", t("step.findTools"), ("need", "query")),
    INSPECT_SCREENSHOT: StepView("eye", t("step.viewScreenshot"), ("question",)),
}


class ToolRegistry:
    def __init__(self, tools: Sequence[ToolDef] = BUILTIN_TOOLS) -> None:
        self._tools = tuple(tools)

    def catalog(self) -> tuple[ToolDef, ...]:
        return self._tools

    def uses_workspace(self, tool_names: Iterable[str]) -> bool:
        picked = set(tool_names)
        return any(t.uses_workspace and t.name in picked for t in self._tools)

    def step_views(self) -> dict[str, StepView]:
        out = dict(_SERVER_TOOL_STEPS)
        for tool in self._tools:
            out.update(tool.steps)
        return out

    def irreversible(self) -> frozenset[str]:
        return frozenset().union(*(t.irreversible for t in self._tools))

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
