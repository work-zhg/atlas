"""会话与消息 API schema（文档 §11.2）。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from atlas_engine.contracts import ApprovalMode
from atlas_engine.contracts.mcp_naming import SERVER_NAME_PATTERN
from atlas_engine.contracts.suspension import SuspensionReason
from pydantic import BaseModel, BeforeValidator, Field

from .device import ThreadDeviceOut
from .run import RunStatus

#: 用户可以把会话设成的状态。
ThreadStatusIn = Literal["active", "archived"]

#: 会话实际可能处于的状态。
#:
#: ★ "ephemeral" 只属于**一次性子会话**，用户设不出来。它同时承担三件事：
#:   find_subagent 只认 active（于是一次性会话永不被「恢复」命中）、
#:   (parent, subagent_name) 的部分唯一索引只覆盖 active（于是同一个一次性
#:   子智能体可以真并行）、以及在界面上一眼区分「持续协作的助理」与
#:   「跑完就算」的一次性执行体。
#: preview = 智能体编辑页的调试预览（不进会话列表，每一轮按草稿运行）
ThreadStatus = Literal["active", "archived", "ephemeral", "preview"]
TitleSource = Literal["pending", "generated", "fallback", "manual"]


class ThreadCreate(BaseModel):
    agent_id: UUID
    title: str = Field(default="", max_length=256)
    # ★ 出站凭据档案（credential_profiles、git_profile）取消了：凭据只看以谁的身份运行，不按会话选
    #   （c4-model/agent/credentials/design-credentials.html 原理 3）。旧调用方还传的话照收、忽略
    #: 用户记忆：传 off 关闭（不抽取、不注入、不挂检索工具）。服务账号的会话按账号设置，默认关闭
    memory: Literal["on", "off"] | None = None
    #: 工作目录：工作空间里的一个目录（相对用户文件的根，如「Q3 销售分析」）。不传就用
    #: workspace（没指定目录的会话共用）。建会话时定下、之后不能换（它是沙箱里的 cwd）；
    #: 不能是根目录、隐藏目录
    workspace_dir: str | None = Field(default=None, max_length=1024)
    #: 应用工作空间的编号（POST /v1/app-workspaces 申请的）：会话把它当工作目录，沙箱里挂在 /space。
    #: 只有登记它的应用能指定，智能体必须以数字员工为权限；和 workspace_dir 二选一
    app_workspace: UUID | None = None
    #: 附带的平台服务：MCP 网关上平台登记的服务名（如 teamflow）。这个会话的每一轮自动装上它们的
    #: 工具，不用在智能体上配。只有业务应用能给；没登记、停用了的那一轮跳过并提示。子会话没有
    platform_services: list[Annotated[str, Field(pattern=SERVER_NAME_PATTERN)]] = Field(
        default_factory=list, max_length=8
    )
    #: 本机 CLI 智能体：跑在哪台电脑（不传 = 默认设备）、哪个项目目录（不传 = 「默认项目地址 /
    #: 会话 id」，一个新的空目录）。建会话时定下、之后不能换；别的智能体传了也不用
    device_id: UUID | None = None
    project_dir: str | None = Field(default=None, max_length=1024)


class ThreadUpdate(BaseModel):
    """重命名会把 title_source 置为 manual —— 之后永不被自动生成覆盖（决策 5）。"""

    title: str | None = Field(default=None, max_length=256)
    status: ThreadStatusIn | None = None


class ThreadRunState(BaseModel):
    """会话最近一个 run 的状态 —— 列表上的「运行中 / 待审批 / 等待子智能体 / 失败」。"""

    id: UUID
    status: RunStatus
    #: 挂起时在等什么
    waiting: list[SuspensionReason] = []
    #: 需要用户处理：本 run 或它委派出去的子 run 在等审批或提问（原生挂起，或 CLI 在线等权限）
    needs_approval: bool = False


class ThreadApprovalOut(BaseModel):
    """审批模式（doc/native-approval-mode-design.html）：输入框旁的选择器据此渲染。"""

    #: 下一条消息将用的模式：会话记住的选择（仍在允许范围里），否则智能体默认
    mode: ApprovalMode
    default_mode: ApprovalMode
    #: 按严格程度从高到低
    allowed_modes: list[ApprovalMode]


class ThreadModelOut(BaseModel):
    """主模型（输入框旁的模型选择器据此渲染）。可选的模型按智能体的 Key 列出（GET /v1/models）。"""

    #: 下一条消息将用的模型：会话记住的选择，否则智能体配置的
    model: str
    #: 智能体配置的主模型
    default_model: str
    #: False = CLI 智能体：模型在拉起 CLI 时就定了，要换去智能体配置里改
    switchable: bool


class ThreadOut(BaseModel):
    id: UUID
    agent_id: UUID
    agent_slug: str
    agent_name: str
    agent_avatar_key: str
    title: str
    title_source: TitleSource
    status: ThreadStatus
    #: 非空即「这是某个会话的子智能体会话」。子会话不出现在会话列表里，
    #: 只作为父会话详情页上的可展开分支（设计 §02）。
    parent_thread_id: UUID | None = None
    subagent_name: str | None = None
    memory: Literal["on", "off"] = "on"
    #: 会话记住的审批模式选择（NULL = 没选过，用智能体默认）
    approval_mode: ApprovalMode | None = None
    #: 审批模式的可选范围与当前值。只在单条详情上计算；acp 智能体为空（权限由 CLI 管）
    approval: ThreadApprovalOut | None = None
    #: 会话记住的模型选择（NULL = 跟随智能体配置的模型）
    model: str | None = None
    #: 主模型的当前值与能否切换。只在单条详情上计算；子会话为空（SubAgent 用自己配置的模型）
    model_choice: ThreadModelOut | None = None
    #: 建会话的业务应用（如 teamflow）；人直接建的为空。非空时从 Atlas 侧只读（内网身份传递 §7.3）
    source_app: str | None = None
    #: 工作目录（相对用户文件的根）：建会话时定下，子会话与根会话相同
    workspace_dir: str = ""
    #: 本机 CLI 会话跑在哪台电脑、哪个目录；不是本机 CLI 会话为空。在线状态只在单条详情上查
    device: ThreadDeviceOut | None = None
    #: 本会话下的子会话数。★ 删除确认要显示它：删父会话会**级联删掉**所有
    #: 子会话的 message / run / run_event，影响面比改造前大得多。
    #: 只在单条详情上计算，列表接口恒为 0（避免 N+1）。
    subagent_thread_count: int = 0
    #: 当前还在跑的 run。刷新页面后前端据此恢复事件流 —— 断线续传的
    #: 机制（Last-Event-ID + run_event 归档）本来就有，缺的只是入口。
    #: 与 subagent_thread_count 同款：只在单条详情上计算，列表恒为 None。
    active_run_id: UUID | None = None
    #: 最近一个 run 的状态（列表与详情都给；一页两次查询，不 N+1）
    last_run: ThreadRunState | None = None
    message_count: int
    compact_count: int
    latest_state: dict[str, Any]
    created_at: datetime
    updated_at: datetime


#: 一次最多按 id 取几个会话
THREAD_BATCH_MAX = 200


class ThreadBatchIn(BaseModel):
    ids: list[UUID] = Field(max_length=THREAD_BATCH_MAX)


class ThreadBriefOut(BaseModel):
    """给「出处」这类链接用：叫什么、点过去是哪个（子会话点到它的父会话）。"""

    id: UUID
    title: str
    parent_thread_id: UUID | None = None


class ThreadBatchOut(BaseModel):
    #: 已删除的、不是自己建的不在里面
    data: list[ThreadBriefOut]


class ThreadListOut(BaseModel):
    data: list[ThreadOut]
    next_cursor: str | None = None


class MessageOut(BaseModel):
    id: UUID
    thread_id: UUID
    run_id: UUID | None
    role: Literal["user", "assistant"]
    content: list[dict[str, Any]]
    created_at: datetime


class WorkspaceFile(BaseModel):
    #: 相对工作区根的路径，如 assets/app.js
    path: str
    size: int
    modified_at: str | None = None
    #: 对象存储的 ETag（去引号）。预览据此判断内容是否变了
    etag: str | None = None


class WorkspaceFilesOut(BaseModel):
    """会话工作区里的文件（右侧「文件」面板）。子会话看的是父会话的工作区（共享）。"""

    #: False = 没配对象存储：这个部署没有文件能力（不是「还没有文件」）
    configured: bool
    data: list[WorkspaceFile]
    #: 文件太多，只列了前一部分
    truncated: bool = False


class SandboxFileIn(BaseModel):
    #: 沙箱里的绝对路径，父目录要已经存在（如 /tmp/x.tar）
    path: str = Field(min_length=2, max_length=1024, pattern=r"^/")
    content_b64: str


class SandboxExecIn(BaseModel):
    """在会话正在运行的评测档沙箱里执行一条命令（评测原地校验用）。"""

    command: str = Field(min_length=1, max_length=100_000)
    #: 省略 = 会话所用工作区（/data/{根会话}/workspace）
    cwd: str | None = Field(default=None, pattern=r"^/")
    #: 秒；省略 = 不限
    timeout_s: int | None = Field(default=None, gt=0)
    #: 执行前先写进沙箱的文件
    files: list[SandboxFileIn] = Field(default_factory=list, max_length=20)


class SandboxExecOut(BaseModel):
    #: None = 命令被中断，没有退出码
    exit_code: int | None
    #: 合并的 stdout + stderr；过长时保留头尾
    output: str
    truncated: bool


class PreviewSessionOut(BaseModel):
    """文件预览站点的入口。base_url 以 / 结尾，文件地址 = base_url + 逐段编码的路径。"""

    base_url: str
    #: 空闲到这个时间点就失效；每次访问都会续期
    expires_at: datetime


class MessageListOut(BaseModel):
    """倒序分页：最新的在前，前端向上滚动加载更旧的。"""

    data: list[MessageOut]
    next_cursor: str | None = None


#: 「没帮助」的原因。存编码，显示成什么字由界面定
FeedbackReason = Literal["inaccurate", "misunderstood", "verbose", "wrong_action", "other"]
#: 已经装在手机上的旧 App 提交的还是界面上的字
_REASON_TEXT = {
    "内容不准确": "inaccurate",
    "没理解我的意思": "misunderstood",
    "太啰嗦": "verbose",
    "操作有误": "wrong_action",
    "其他": "other",
}


class FeedbackIn(BaseModel):
    rating: Literal["up", "down"]
    reasons: list[Annotated[FeedbackReason, BeforeValidator(lambda v: _REASON_TEXT.get(v, v))]] = (
        Field(default_factory=list, max_length=10)
    )
    comment: str = Field(default="", max_length=2000)


class FeedbackOut(BaseModel):
    message_id: UUID
    rating: Literal["up", "down"]
    #: 编码（FeedbackReason）；很早以前存的、对不上编码的是原文
    reasons: list[str] = []
    comment: str = ""


class FeedbackListOut(BaseModel):
    data: list[FeedbackOut]
