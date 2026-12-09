"""内置工具注册表 —— 工具知识的唯一来源。

此前同一个工具的信息散落三处：agent.py 的 SUPPORTED_TOOLS frozenset、
_middleware_for 的 if 链、server/services/meta.py 手写的目录条目。
三处靠人肉同步，编译器不会提醒漏了哪处 —— 工具目录「说谎」
（web_search 标可用但 build_agent 不认）就是这么产生的。

现在加一个工具 = 在 BUILTIN_TOOLS 加一个 ToolDef。目录、中间件装配、
可用性判断全部从这张表派生。

★ 分层注意：display_name / description 是给 /v1/tools 目录用的展示文案。
  它们放在 engine 是刻意的取舍 —— 拆到 server 会让「加一个工具」重新
  变成改两处。engine 的错误消息本就面向用户（中文），这里保持一致。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from atlas_engine.contracts import ToolEffect
from atlas_engine.contracts.tool_names import (
    ASK_USER_QUESTION,
    CHART_TOOL,
    RENDER_CHART,
    SUBAGENT_TOOL,
)

if TYPE_CHECKING:
    from atlas_engine.contracts.spec import AgentSpec
    from atlas_engine.contracts.tools import ToolSpec

#: MCP 工具的命名前缀：mcp:<server>:<tool>。
#: 它们由 server 解析后以 extra_tools 注入，不在本表内。
MCP_PREFIX = "mcp:"


TODO_TOOL = "write_todos"
FILESYSTEM_TOOL = "filesystem"
BASH_TOOL = "bash"
#: 记忆的写入工具（doc/memory-design.html §4.3）。读取（常驻块 + load_memory）不用勾，开着记忆就有
MEMORY_TOOL = "memory"
#: 向用户提问（doc/ask-user-question-design.html）。注册名与模型侧名相同
ASK_USER_TOOL = ASK_USER_QUESTION


def _todo_middleware() -> Any:
    # 用 kernel 拷来的那份而不是上游的：todos 要能从输入交回图（见 kernel/middleware/todo.py）
    from atlas_engine.kernel.middleware.todo import TodoListMiddleware

    return TodoListMiddleware()


def _todo_reminder() -> Any:
    """好几步没更新待办时的提醒。内容由待办给，上下文管理负责追加和控制总量。"""
    from atlas_engine.kernel.middleware.todo import todo_reminder

    def source(state: Mapping[str, Any]) -> list[tuple[str, str]]:
        text = todo_reminder(state)
        return [("todo", text)] if text else []

    return source


#: filesystem 的文件工具。★ 刻意不含 execute —— 它归 SandboxMiddleware，
#: 只随 sandbox 出现，在此之前模型根本不该看到它（Sandbox 设计 §2 缺口 2）。
#:
#: 没有 ls / glob / grep：三者合成 search（前缀 + 文件名 glob）。
#: 内容检索对象存储做不到，归 execute —— 见 SEARCH_TOOL_DESCRIPTION。
FS_TOOL_NAMES: tuple[str, ...] = (
    "read_file",
    "write_file",
    "edit_file",
    "delete",
    "search",
)


def filesystem_tools_for(tool_names: frozenset[str] | set[str]) -> list[str]:
    """装配（assemble.build_graph）交给文件中间件的工具白名单。

    未勾 filesystem 时传空表：kernel 不装 FilesystemMiddleware，模型看不到任何文件工具。
    （它以前是恒装的脚手架 —— 大结果外置挂在上面；外置已归上下文管理。）

    ★ 取代了原来的 filesystem_allowlist(tool_names, sandbox=)。那个函数既管
      白名单又管 execute，还藏着一条隐式联动：**勾了 bash 就自动获得全部
      文件工具**（理由是「bash 写的文件 read_file 要能读到」）。拆分后
      execute 归 SandboxMiddleware，两者各勾各的：只勾 Shell 时模型只有 execute，
      不会被偷偷补上文件工具。
    """
    return list(FS_TOOL_NAMES) if FILESYSTEM_TOOL in tool_names else []


@dataclass(frozen=True)
class ToolDef:
    """一个内置工具的全部知识。

    implemented: 本期是否接入 —— 目录里的 available 列。
    middleware:  装配进 agent 图的中间件工厂；None 表示该工具不经中间件
                 提供（task 由 assemble.build_graph 按 spec.subagents 装）。
    requires:    spec 层面的额外前提。不满足时该工具视同未接入，
                 会出现在 unsupported_tools() 里 —— §13.2 不允许
                 「勾了却静默不生效」。
    model_tool_names:
                 该注册项在**模型侧**实际出现的工具名。多数情况与 name 相同，
                 两处例外：bash 的模型侧名是 execute（D4），filesystem 展开成
                 5 个文件工具。
    effects:     模型侧工具名 → 副作用类别，审批模式据此判定
                 （doc/native-approval-mode-design.html）。
                 按模型侧名声明：filesystem 展开后读写各不相同
    irreversible:不可逆的模型侧工具（delete）。自动模式下不直接放行
    reminder:    每次模型调用时的提醒来源（工厂）。内容由工具给，上下文管理负责追加
    resumable:   接管时能否用同一个调用接上（检查点里有 tool_use、没有结果的调用）。
                 能：续跑用同一个 tool_call_id 重放；不能：补「结果未知」交给模型判断
    """

    name: str
    display_name: str
    description: str
    implemented: bool
    note: str | None = None
    middleware: Callable[[], Any] | None = None
    requires: Callable[[AgentSpec], bool] | None = None
    model_tool_names: tuple[str, ...] = ()
    effects: Mapping[str, ToolEffect] = field(default_factory=dict)
    irreversible: frozenset[str] = frozenset()
    reminder: Callable[[], Any] | None = None
    resumable: bool = False

    def model_names(self) -> tuple[str, ...]:
        """模型侧工具名；未显式声明时就是 name 本身。"""
        return self.model_tool_names or (self.name,)


#: ★ 加新工具改这里，其余全部派生。顺序即 /v1/tools 的展示顺序。
BUILTIN_TOOLS: tuple[ToolDef, ...] = (
    ToolDef(
        name=TODO_TOOL,
        display_name="待办清单",
        description="内核计划能力，TodoCard 的数据源",
        implemented=True,
        middleware=_todo_middleware,
        reminder=_todo_reminder,
        effects={TODO_TOOL: ToolEffect.PLAN},
    ),
    ToolDef(
        name=ASK_USER_TOOL,
        display_name="向用户提问",
        description="需求不清楚时向用户提选择题（带推荐项），用户回答后在同一轮继续",
        implemented=True,
        note="子智能体里不生效；没有人在线回答的场景（纯接口调用）不要勾选",
        # 问用户不改变任何东西：任何审批模式下都允许（它装在 PermissionMiddleware 外层，自己处理）
        effects={ASK_USER_TOOL: ToolEffect.PLAN},
        # middleware=None：要注入审批门禁，由 build.py 装配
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
        display_name="虚拟文件系统",
        description="read_file / write_file / ls，中间产物落盘",
        implemented=True,
        # middleware=None：文件工具由 kernel 的 FilesystemMiddleware 提供（要注入工作区），
        # 本表只决定白名单 —— 见 filesystem_tools_for 与 build_graph。
    ),
    ToolDef(
        name=SUBAGENT_TOOL,
        display_name="子智能体委派",
        description="把子任务交给专门的子智能体，在独立上下文里执行",
        implemented=True,
        note="需要在下方配置至少一个子智能体，否则勾选无效",
        # 勾了 task 却没配子智能体 = 等于没开，必须报出来
        requires=lambda spec: bool(spec.subagents),
        effects={SUBAGENT_TOOL: ToolEffect.DELEGATE},
    ),
    ToolDef(
        name=MEMORY_TOOL,
        model_tool_names=("save_memory", "forget_memory"),
        display_name="记忆（保存 / 遗忘）",
        description=(
            "在对话中保存、遗忘关于用户的长期记忆：用户要求记住的、对 Agent 的纠正、"
            "确定下来的约定。读取不用勾选：开着记忆的会话都有常驻记忆和按需加载"
        ),
        implemented=True,
        note="需要服务端接入记忆服务（MEMORY_BASE_URL）；子智能体里不生效（只读）",
        # ★ 记忆的写入不走审批：每次写入用户当场可见、可以撤销（记忆设计 §4.7），
        #   也不改会话工作区 —— 按 PLAN 归类，任何审批模式下都放行。
        #   load_memory 不在本项的模型侧名里（它随记忆自动挂上），副作用一并在这里声明
        effects={
            "save_memory": ToolEffect.PLAN,
            "forget_memory": ToolEffect.PLAN,
            "load_memory": ToolEffect.READ,
        },
        # middleware=None：经 hooks.extra_tools 注入 —— 关联主键（会话所属用户）
        #   要从会话上下文闭包捕获，那是 server 才有的东西。
    ),
    ToolDef(
        name=CHART_TOOL,
        model_tool_names=(RENDER_CHART,),
        display_name="图表",
        description="在对话里画折线图、柱状图、饼图等，数据可以直接给或来自工作区文件",
        implemented=True,
        note="原生、CLI 智能体都能勾；本机 CLI 只能直接给数据",
        # ★ 画图只读数据、不改工作区和外部系统：任何审批模式（包括规划）都直接放行。
        #   不在 ToolSpec 上声明 readOnlyHint：那个判据还管「结果清掉后再调一次就能拿回来」，
        #   重调会再画一张图
        effects={RENDER_CHART: ToolEffect.READ},
        # middleware=None：图表组件构造好 ToolSpec 经 extra_tools 交进来（会话、工作目录要闭包捕获）
    ),
    ToolDef(
        name=BASH_TOOL,
        # 模型看到的是 execute（D4）
        model_tool_names=("execute",),
        effects={"execute": ToolEffect.EXECUTE},
        # ★ 沙箱按 (run, tool_call) 记了执行账本（Redis）：同一个调用重放时接上还在跑的命令、
        #   或读回已经跑完的输出，不会再跑一遍
        resumable=True,
        display_name="Shell",
        description="在会话专属的沙箱内执行命令（模型侧工具名为 execute）",
        # K8s Pod 沙箱（doc/native-sandbox-design.html）。可用性还取决于服务端是否开启
        # （SANDBOX_ENABLED）：没开时装配期明确报错，工具目录也标不可用（同记忆）。
        implemented=True,
        note="需要服务端开启沙箱（SANDBOX_ENABLED）",
        # ★ 不要求同时勾 filesystem：只有 Shell 是合法配置（模型用命令读写文件），装配也从来
        #   没按它拦过 —— 曾经声明了 requires，结果 run 开始时报「不支持」，execute 却照常可用
    ),
)

_BY_NAME: dict[str, ToolDef] = {t.name: t for t in BUILTIN_TOOLS}


def tool_effects(extra_tools: Iterable[Any] = ()) -> dict[str, ToolEffect]:
    """模型可能调用的工具名 → 副作用类别。审批模式按它判定。

    内置工具取注册表的声明；其余工具（MCP、知识库检索等）按 MCP 的约定看 metadata 里的
    readOnlyHint —— MCP 工具的注解由 providers/mcp/native.py 放进 metadata，平台自己造的只读工具
    也照此声明。
    没声明只读的一律 EXTERNAL（最保守）；不在这张表里的工具，中间件同样按 EXTERNAL 处理。
    """
    out: dict[str, ToolEffect] = {}
    for tool in BUILTIN_TOOLS:
        out.update(tool.effects)
    for tool in extra_tools:
        metadata = getattr(tool, "metadata", None) or {}
        read_only = metadata.get("readOnlyHint") is True
        out.setdefault(tool.name, ToolEffect.READ if read_only else ToolEffect.EXTERNAL)
    return out


def read_only_tools(specs: Iterable[ToolSpec] = ()) -> frozenset[str]:
    """server 交来的工具（MCP、知识库检索等）里声明了只读的：结果清掉后再调一次就能拿回来。

    ★ 和 tool_effects 同一个判据（MCP 的 readOnlyHint），只是这里看的是转成框架工具之前的 ToolSpec。
    """
    return frozenset(s.name for s in specs if s.annotations.get("readOnlyHint") is True)


def irreversible_tools() -> frozenset[str]:
    """不可逆的模型侧工具名（自动模式下不直接放行）。"""
    return frozenset().union(*(t.irreversible for t in BUILTIN_TOOLS))


def middleware_for(tool_names: frozenset[str] | set[str]) -> list[Any]:
    """按 spec.tool_names 装配中间件。未知名字在这里忽略 ——
    报告职责在 unsupported_tools()，装配职责在这里，不重复。"""
    out: list[Any] = []
    for tool in BUILTIN_TOOLS:
        if tool.name in tool_names and tool.middleware is not None:
            out.append(tool.middleware())
    return out


def resumable(tool_name: str) -> bool:
    """接管时这个工具（模型侧名）能不能用同一个调用接上。外部工具（MCP 等）一律不能。"""
    return any(tool_name in t.model_names() for t in BUILTIN_TOOLS if t.resumable)


def reminders_for(tool_names: frozenset[str] | set[str]) -> list[Any]:
    """勾选的内置工具给出的提醒来源（ReminderSource），交给上下文管理。"""
    return [t.reminder() for t in BUILTIN_TOOLS if t.name in tool_names and t.reminder is not None]


def unsupported_tools(spec: AgentSpec) -> list[str]:
    """spec 里请求了但实际不生效的工具。

    调用方应当把它报出来而不是静默忽略（§13.2）：
      · 未知名字 / 本期未接入（implemented=False）
      · requires 前提不满足（如 task 没配子智能体）
      · mcp:* 放行 —— 可用性由 server 侧判定，解析不到时自会报错
    """
    out: list[str] = []
    for name in spec.tool_names:
        if name.startswith(MCP_PREFIX):
            continue
        tool = _BY_NAME.get(name)
        unavailable = tool is None or not tool.implemented
        unmet = tool is not None and tool.requires is not None and not tool.requires(spec)
        if unavailable or unmet:
            out.append(name)
    return sorted(out)
