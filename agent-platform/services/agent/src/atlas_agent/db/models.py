"""Atlas 业务表（文档 §5.1）。

注意两件事：
  1. 本项目没有接 checkpointer，历史每轮从 message 表重建（见 services/compaction.py）。
     所以这里就是全部的持久化 schema，没有另一半藏在 LangGraph 自建表里。
  2. message 表永远保留完整原文；上下文压缩只改写重建时的输入（文档 §7.4）。

**列类型一律用 atlas_servicekit 的**，不直接引 `sqlalchemy.dialects.postgresql` ——
schema 定义里出现厂商名，整张表就和那一家焊死了。

**不建外键**（迁移 0013 起）：引用完整性与级联删除由代码逻辑负责，表上只保留
引用列与索引。新增表、新增列时不要再写 `ForeignKey(...)`。

**租户**（迁移 0047，c4-model/infra-platform/code-tenancy.html）：业务表都继承 TenantOwned，
多一列 tenant_uuid，查询自动按当前租户过滤、新行自动填当前租户（atlas_tenancy）。不是租户表的
只有两张：model_catalog（产品自带的模型能力）、sandbox_template（运营中心管的运行环境）。
名字类的唯一约束一律带上租户（智能体 slug、service_model 的用途、指令的 owner）。
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONType, JSONTypeNullable, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from pydantic import SecretStr
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..domain.workspace_layout import WORKSPACE_DIR_MAX, app_space_prefix
from ..sandbox.base.lifecycle.state import SandboxState
from .base import Base, TimestampMixin


def _pk() -> Mapped[int]:
    """自增主键 id，只在库内使用：不对外、不做关联（迁移 0029）。

    ★ 对外和表间引用一律用 xxx_uuid。`run.id` 是库内的整数，不是 run 的 id。
    """
    return mapped_column(BigInteger, primary_key=True, autoincrement=True)


def _logical_key() -> Mapped[UUID]:
    """逻辑主键 xxx_uuid：表间引用和 API 都用它。

    默认值在 Python 侧生成（UUIDv7）—— gen_random_uuid() 是 PG 内置函数，
    MySQL 没有对应物。副作用是好的：insert 之前就知道它。
    """
    return mapped_column(UUIDType, nullable=False, default=uuid7)


class AppUser(TenantOwned, Base):
    """用户中心用户在 Atlas 的投影（权限设计 §5）。

    ★ id 直接用用户中心的用户 id：created_by、对象存储路径、Pod 配额标签、记忆的 user_id
      都是它，不再映射。资料以用户中心为准，登录与授权快照刷新时同步；角色不存库。
    表名不能用 "user" —— 那是 SQL 保留字。
    """

    __tablename__ = "app_user"

    id: Mapped[int] = _pk()
    user_uuid: Mapped[UUID] = _logical_key()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # String 而非 Text：它进了唯一索引，而 MySQL 不能给无长度的 TEXT 建索引
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    account: Mapped[str | None] = mapped_column(String(128), nullable=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    dept_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dept_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    #: active | disabled（停用的用户所有请求 401，执行器不再为他启动新的 run）
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_uuid", name="uk_app_user_uuid"),
        Index(
            "ux_app_user_external_id",
            "tenant_uuid",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
    )


class ModelCatalog(Base):
    """模型平台没登记规格时的兜底上限，以及 prompt 缓存的实测数据（文档 §3 D2）。

    思考、力度、温度能不能传看模型平台登记的参数，不在这里（迁移 0059 删了那几列）。
    min_cacheable_tokens 来自 2026-08-19 实测。
    """

    __tablename__ = "model_catalog"

    id: Mapped[int] = _pk()
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    context_window: Mapped[int] = mapped_column(Integer, nullable=False)
    max_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    supports_cache: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # ★ prompt 缓存最小可缓存前缀，非单调：opus-5=512 / sonnet-5=1024 / haiku-4-5=4096
    min_cacheable_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint("model", name="uk_model_catalog_model"),
        CheckConstraint("context_window > 0", name="context_window_positive"),
        CheckConstraint("max_output_tokens > 0", name="max_output_positive"),
    )


class Agent(TenantOwned, Base, TimestampMixin):
    __tablename__ = "agent"

    id: Mapped[int] = _pk()
    agent_uuid: Mapped[UUID] = _logical_key()
    #: 租户内唯一（uq_agent_tenant_slug）
    slug: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # TEXT 列的默认值挪到 Python 侧：MySQL 不接受 TEXT/JSON 的字面量默认值（1101）
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    avatar_key: Mapped[str] = mapped_column(String(32), nullable=False, server_default="general")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    current_version_uuid: Mapped[UUID | None] = mapped_column(
        UUIDType,
        nullable=True,
    )
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 权限类型（迁移 0023，数字员工设计 §7.1）：只决定这个 Agent 的 run 发出的调用
    #: X-Auth-Uid 写谁。
    #:   user   以人为权限：X-Auth-Uid = 使用者，能做的就是使用者自己能做的
    #:   agent  以 Agent 为权限：X-Auth-Uid = 数字员工，只看数字员工在用户中心的授权，
    #:          不与使用者取交集或并集 —— 谁来用结果都一样
    auth_subject: Mapped[str] = mapped_column(String(8), nullable=False, server_default="user")
    #: 用户中心里这个 Agent 的数字员工（两种类型都有：审计、切换类型都用它）。回填前为空
    digital_employee_uid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 编辑器里自动保存的草稿（迁移 0042）：不产生版本，「发布」时才写版本。None = 没有未发布的修改
    draft_spec: Mapped[dict | None] = mapped_column(JSONTypeNullable, nullable=True)
    draft_updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 编辑版本（迁移 0055）：草稿或当前版本每变一次加一。编辑器保存草稿、发布、放弃修改时带上
    #: 自己载入时看到的，对不上回 409 —— 两个人同时编辑，后存的不会悄悄盖掉先存的
    draft_rev: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    #: 最后一次改编辑状态（存草稿、放弃修改、发布）的人：冲突时告诉对方是谁改的
    draft_updated_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    __table_args__ = (
        UniqueConstraint("agent_uuid", name="uk_agent_uuid"),
        UniqueConstraint("tenant_uuid", "slug", name="uq_agent_tenant_slug"),
        CheckConstraint("status IN ('draft','enabled','archived')", name="status_enum"),
        CheckConstraint("auth_subject IN ('user','agent')", name="auth_subject_enum"),
    )

    @property
    def acts_as_itself(self) -> bool:
        """以 Agent 为权限：run 按数字员工判，而不是按使用者。"""
        return self.auth_subject == "agent"


class AgentVersion(TenantOwned, Base):
    """★ 配置版本快照：run 必须能指回"当时用的哪份配置"（文档 §5.4）。"""

    __tablename__ = "agent_version"

    id: Mapped[int] = _pk()
    agent_version_uuid: Mapped[UUID] = _logical_key()
    agent_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec: Mapped[dict] = mapped_column(JSONType, nullable=False)
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )
    #: release = 发布出的版本；preview = 调试预览按草稿拍的快照（迁移 0042）：
    #: 不进版本历史，版本号取负数，不占发布版本的编号
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="release")
    #: 发布时写的「这次改了什么」
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")

    __table_args__ = (
        UniqueConstraint("agent_version_uuid", name="uk_agent_version_uuid"),
        UniqueConstraint("agent_uuid", "version", name="uq_agent_version"),
        CheckConstraint("kind IN ('release','preview')", name="ck_agent_version_kind"),
    )


def _creator(context: Any) -> Any:
    """thread.owner_uuid 没给时：创建人（以人为权限）。"""
    return context.get_current_parameters()["created_by_uuid"]


class Thread(TenantOwned, Base, TimestampMixin):
    __tablename__ = "thread"

    id: Mapped[int] = _pk()
    thread_uuid: Mapped[UUID] = _logical_key()
    agent_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # 决策 5：pending|generated|fallback|manual。manual 永不被自动覆盖。
    title_source: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    # 冗余快照（文档 §6 纪律 2）：可从事件流重建，丢了不影响正确性。
    latest_state: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    # ★ 摘要、覆盖边界、压缩次数和熔断计数在 thread_context（迁移 0033）：只有上下文管理读写
    # ── 子会话（迁移 0007）─────────────────────────────────────────
    # NULL = 用户会话；非空 = 某个会话的子智能体会话。子会话不出现在
    # 会话列表里 —— 它是父会话的一部分，不是用户的一段独立对话。
    parent_thread_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 与 parent_thread_id 组成恢复的查找键（唯一）。
    subagent_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # ★ 出站凭据档案（credential_profiles，迁移 0036）在 0054 删了：凭据只看以谁的身份运行，
    #   不按会话选（c4-model/agent/credentials/design-credentials.html 原理 3）
    #: 建会话的业务应用（X-Caller-App，如 teamflow；内网身份传递 §7.3）。人直接建的为空。
    #: 同一应用来访时信任它已做过授权；从别处来只读。子会话继承父会话
    source_app: Mapped[str | None] = mapped_column(String(32), nullable=True)
    #: 用户记忆：on | off。off = 不抽取、不注入、不挂检索工具（业务应用建的会话默认 off）
    memory: Mapped[str] = mapped_column(String(8), nullable=False, server_default="on")
    #: 用户在会话里选的审批模式 plan | manual | auto（迁移 0022），作用于下一个 run。
    #: NULL = 用智能体的默认模式（doc/native-approval-mode-design.html）
    approval_mode: Mapped[str | None] = mapped_column(String(8), nullable=True)
    #: 用户在会话里选的主模型（迁移 0043），作用于之后的 run。NULL = 跟随智能体配置的模型。
    #: 只对原生智能体的根会话生效（executor/segment.py）
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 会话树的根（迁移 0021）。NULL = 自己就是根；子会话建出时取父会话的根
    #: （ThreadRepository.create）。SubAgent 可以继续派 SubAgent，所以不能再由
    #: `parent_thread_id or id` 派生 —— 那只往上看一层。
    #:
    #: ★ 两件事挂在它上面，而它们是不同的关切：
    #:     工作区   SubAgent 读写根会话的 /workspace
    #:     事件流   一个会话一条流，子孙 run 的事件都进根会话那条
    #:   共用同一个值是巧合（都是「根」），不是耦合 —— 所以各自有名字。
    root_thread_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 工作目录（迁移 0044）：相对这个人的 files/。建会话时定下 —— 指定了就用指定的（工作空间里的
    #: 一个目录，多个会话可以共用），没指定就是 workspace；之后不变（它是沙箱里命令和 CLI 的
    #: cwd）。子会话建出时复制父会话的，所以整棵会话树是同一个（domain/workspace_layout.py）
    workspace_dir: Mapped[str] = mapped_column(String(WORKSPACE_DIR_MAX), nullable=False)
    #: 文件主体（迁移 0050，sandbox/design-workspace-subject.html）：会话的文件归谁、沙箱记在
    #: 谁名下。以人为权限是创建人，以数字员工为权限是数字员工（AuthSubjectPolicy，即
    #: auth/subject.py 的 workspace_owner）；建会话时定、不改（改了权限类型只影响新会话），
    #: 子会话照搬根会话的。workspace_dir 相对它的 files/
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, default=_creator)
    #: 文件主体的种类：user | agent。agent = 以数字员工为权限：一棵会话树一个沙箱；对这个数字员工有
    #: 使用权的人都能看、能答、能停（auth/authz.py）
    owner_kind: Mapped[str] = mapped_column(String(8), nullable=False, server_default="user")
    #: 用的应用工作空间（app_workspace.space_uuid）：给了它，工作目录就是它（挂到 /space），
    #: workspace_dir 不用。只有以数字员工为权限的会话能用，由登记它的应用建会话时指定；子会话照搬
    app_workspace_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 本机 CLI 会话跑在哪台电脑、哪个项目目录（迁移 0045，本机 CLI 方案 §2.3）。建会话时定下、
    #: 之后不变：CLI 的会话记录在那台电脑上，换电脑或换目录就接不上之前的上下文。
    #: 都为 NULL = 不是本机 CLI 会话，或者还没定（被委派建出的子会话在第一轮定：默认设备 +
    #: 「默认项目地址 / 根会话 id」）。目录是电脑上的路径，可含 ~，在电脑上展开
    device_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    device_project_dir: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    @property
    def owned_by_agent(self) -> bool:
        """以数字员工为权限：文件归数字员工，一棵会话树一个沙箱。"""
        return self.owner_kind == "agent"

    @property
    def space_prefix(self) -> str | None:
        """用的应用工作空间在对象存储里的前缀；不用为 None。

        ★ 只有登记它的应用能把它挂给会话，而会话的 source_app 就是建会话的应用，所以前缀按
          source_app 算，不用回查 app_workspace。
        """
        if self.app_workspace_uuid is None or self.source_app is None:
            return None
        return app_space_prefix(self.source_app, self.app_workspace_uuid)

    @property
    def sandbox_thread_id(self) -> UUID:
        """原生沙箱按哪个会话绑定 —— 会话树的根：SubAgent 和根会话共用一个沙箱。

        ★ 工作目录不挂在它上面（看 workspace_dir）：两个根会话可以共用一个工作目录，各自绑沙箱。
        """
        return self.root_thread_uuid or self.thread_uuid

    @property
    def stream_thread_id(self) -> UUID:
        """事件流归属的会话。

        ★ 子孙 run 的事件必须进**根会话**那条流，否则「一个会话看到所有事」
          这条承诺不成立 —— 子 run 活在子会话上，它的流会变成一条谁也不
          订阅的孤流（这正是审批弹窗在 SubAgent 挂起期间消失的根因，
          doc/detail/suspension.html §06）。
        """
        return self.root_thread_uuid or self.thread_uuid

    def rename(self, title: str) -> None:
        """用户改名。★ 改过的标题永不被自动生成覆盖（决策 5）。"""
        self.title, self.title_source = title, "manual"

    def remember_mode(self, mode: str) -> None:
        """记住用户选的审批模式，作用于之后的消息。"""
        self.approval_mode = mode

    def place_on(self, device_uuid: UUID, project_dir: str) -> None:
        """定下在哪台电脑、哪个目录跑，之后不换。"""
        self.device_uuid, self.device_project_dir = device_uuid, project_dir

    __table_args__ = (
        UniqueConstraint("thread_uuid", name="uk_thread_uuid"),
        Index("ix_thread_list", "status", text("updated_at DESC")),
        # 工作空间里改名、删目录前查「哪些会话在用它」：按文件主体 + 工作目录前缀
        Index("ix_thread_workspace_dir", "owner_uuid", "workspace_dir"),
        CheckConstraint("owner_kind IN ('user','agent')", name="owner_kind_enum"),
        # ★ 恢复的查找键。条件里的 status='active' 是关键的一半：
        #   一次性（ephemeral）子会话以 status='ephemeral' 出生，因此不占这个
        #   键 —— 同一个一次性子智能体于是可以**真并行**（设计 §09），
        #   而持久子智能体的同名委派仍被唯一约束 + 会话串行锁按住。
        Index(
            "ux_thread_subagent",
            "parent_thread_uuid",
            "subagent_name",
            unique=True,
            postgresql_where=text("subagent_name IS NOT NULL AND status = 'active'"),
        ),
        CheckConstraint(
            "title_source IN ('pending','generated','fallback','manual')",
            name="title_source_enum",
        ),
    )


class Device(TenantOwned, Base):
    """一个人配对到平台的一台电脑（聚合根 Device，迁移 0045）。

    c4-model/agent/device/code-device-registry.html。设备只属于一个人；每人至多一台默认设备
    （被委派、调试预览时用它）。设备令牌原文只在配对时交给连接器一次，库里只存 sha256。
    吊销立即生效：令牌失效，设备网关断开它的连接。
    """

    __tablename__ = "device"

    id: Mapped[int] = _pk()
    device_uuid: Mapped[UUID] = _logical_key()
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, default=_creator)
    #: 显示名，默认取电脑名
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false"), default=False
    )
    #: active | revoked
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    #: 最近一次报告的系统、连接器版本
    os: Mapped[str | None] = mapped_column(String(64), nullable=True)
    connector_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    paired_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, server_default=func.now()
    )
    #: 最近一次建立控制连接的时间
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    def make_default(self) -> None:
        self.is_default = True

    def clear_default(self) -> None:
        self.is_default = False

    def seen(self, report: dict[str, Any], at: datetime) -> None:
        """连上来了：记下时间和它报的信息。"""
        self.last_seen_at = at
        self.describe(report)

    def describe(self, report: dict[str, Any]) -> None:
        """它报的系统、连接器版本。"""
        if report.get("os"):
            self.os = str(report["os"])[:64]
        if report.get("connector_version"):
            self.connector_version = str(report["connector_version"])[:32]

    def revoke(self, at: datetime) -> None:
        self.status, self.revoked_at = "revoked", at

    __table_args__ = (
        UniqueConstraint("device_uuid", name="uk_device_uuid"),
        UniqueConstraint("token_hash", name="uk_device_token_hash"),
        Index("ix_device_owner", "owner_uuid"),
        # 部分唯一：只对 is_default = true 的行，每人至多一台默认设备
        Index(
            "uk_device_default",
            "owner_uuid",
            unique=True,
            postgresql_where=text("is_default"),
        ),
        CheckConstraint("status IN ('active','revoked')", name="device_status_enum"),
    )


class AppWorkspace(TenantOwned, Base, TimestampMixin):
    """应用工作空间（迁移 0050，c4-model/agent/code-workspace-app.html）：业务应用为自己的一件事要的
    目录（TeamFlow 的流程空间），不属于任何人或数字员工。

    编号由应用给（同一个编号重复申请得到同一个）；目录 {应用}/{编号}/ 登记时定、不变；只认登记它的
    应用和租户。释放 = 删目录 + 标 released，挂着它的会话之后开新一轮报错。
    """

    __tablename__ = "app_workspace"

    id: Mapped[int] = _pk()
    space_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    app_code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    prefix: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    #: 申请时请求头里的用户
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("space_uuid", name="uk_app_workspace_space"),
        CheckConstraint("status IN ('active','released')", name="status_enum"),
    )

    @property
    def released(self) -> bool:
        return self.status == "released"


class Message(TenantOwned, Base):
    """存 Anthropic content blocks 原始结构。永远保留完整原文（文档 §7.4）。

    ★ 一轮的**中间消息**也在这里：模型发出的 tool_use（assistant 的 block）
      与每个工具的结果（user 的 block）。映射归 domain/messages.py ——
      Anthropic 的 tool_result 本来就是 user 角色，所以 role 只有两个值。
    """

    __tablename__ = "message"

    id: Mapped[int] = _pk()
    message_uuid: Mapped[UUID] = _logical_key()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    #: 'chat' = 对话轮（用户提问 / 助手回答，后者可带 tool_use）；
    #: 'tool_result' = 一批工具结果（role 同为 'user'，靠本列区分）。
    #:
    #: ★ 没有它，「最后一条 user 消息是本轮输入」这条判据就会把一批工具
    #:   结果当成用户的新提问（迁移 0009）。
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="chat")
    content: Mapped[list] = mapped_column(JSONType, nullable=False)
    # ★ 每行必须拿到**互不相同**的时间。消息列表按 (created_at DESC, id DESC) 排序，
    #   并列时退化为按随机 UUID 排 —— 聊天记录顺序变成任意的（见迁移 0003）。
    #
    #   原来用 PG 的 clock_timestamp()（now() 返回的是事务开始时间，同一事务内并列）。
    #   改成 Python 侧生成：clock_timestamp() 是 PG 独有的，而 MySQL 的
    #   CURRENT_TIMESTAMP 虽是每语句取值，默认精度却只到**秒**，同一秒内照样并列。
    #   Python 的 datetime 是微秒精度且逐行求值，两个库上都成立。
    #
    #   代价是时间由应用时钟给出：多实例部署时理论上有时钟偏移。可接受 ——
    #   同一会话的 run 本来就被 Redis 锁串行化，不会有两个实例同时写一条线程。
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=lambda: datetime.now(UTC), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("message_uuid", name="uk_message_uuid"),
        Index("ix_message_thread", "thread_uuid", "created_at"),
        CheckConstraint("role IN ('user','assistant')", name="role_enum"),
        CheckConstraint("kind IN ('chat','tool_result')", name="browser_host_kind_enum"),
    )


class MessageFeedback(TenantOwned, Base):
    """对一条回答的反馈（有帮助 / 没帮助）。一个人对一条回答只有一条，再点就是改（迁移 0041）。"""

    __tablename__ = "message_feedback"

    id: Mapped[int] = _pk()
    feedback_uuid: Mapped[UUID] = _logical_key()
    message_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: up | down
    rating: Mapped[str] = mapped_column(String(8), nullable=False)
    #: 没帮助的原因的编码（schemas/thread.py · FeedbackReason），可以为空
    reasons: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("feedback_uuid", name="uk_message_feedback_uuid"),
        UniqueConstraint("message_uuid", "user_uuid", name="uk_message_feedback_user"),
        CheckConstraint("rating IN ('up','down')", name="ck_message_feedback_rating"),
        Index("ix_message_feedback_thread", "thread_uuid"),
    )


class Run(TenantOwned, Base):
    """一次对话轮次。

    ★ thread_id 与 agent_version_id 都非空（迁移 0006）：试跑移除之后，
      run 必然属于某个会话、必然指向一份已保存的配置版本。可复现性
      （§5.4「run 能回答当时用的哪份配置」）因此由外键而非约定保证。
    """

    __tablename__ = "run"

    id: Mapped[int] = _pk()
    run_uuid: Mapped[UUID] = _logical_key()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    agent_version_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 派出这个子 run 的 run（迁移 0007）。NULL = 用户直接发起的 run。
    #: ★ 子 run 是独立可寻址的执行记录，父行没了不该让它的用量统计跟着消失。
    parent_run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: run 树的根 —— 一轮用户输入的那个 run（迁移 0021）。NULL = 自己就是根。
    #: SubAgent 可以继续派 SubAgent，准入控制按它数「这一轮整棵树累计派了几个」。
    root_run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 在 run 树里的深度：根 0、子 1、孙 2 ……（迁移 0021）。进 TraceEvent.depth，
    #: 前端据此把子孙 run 的过程渲染进 SubAgent 卡片而不是主对话。
    depth: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    #: 发起人（X-Uid，权限设计 §11）：这一轮是谁触发的。与会话所有者可以不同 ——
    #: 业务应用（TeamFlow）的节点会话里，团队其他执行人也能经它发指令。存量可能为空
    created_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 这一轮按谁的权限判（X-Auth-Uid，内网身份传递 §7.2）：执行时发出的一切调用都带它。
    #: 以人为权限 = 发起人；以 Agent 为权限 = 当时 Agent 的数字员工（数字员工设计 §7.3）。
    #: 记下来用于审计与复现（接管的实例也按它；切换权限类型不影响进行中的 run）
    auth_uid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 建 run 时 Agent 的权限类型 user | agent（迁移 0023）。NULL = 旧数据（都是 user）
    auth_subject: Mapped[str | None] = mapped_column(String(8), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="queued")
    #: 挂起时「在等什么」（迁移 0012）。与图的 state.waiting_on 同形
    #: （contracts/suspension.py）：
    #: {"<tool_call_id>": {"reason": "approval", "token": "<approval_id>"}}。
    #: 续跑时与消息一起交回图；留到 run 结束才清（RunQueue.requeue）。
    #:
    #: ★ 没有它，续跑的 barrier 会判错方向：SubAgent 的 barrier 是「子 run 终态」，
    #:   而审批挂起时**没有子 run** —— barrier 立刻满足，于是续跑、又挂起、
    #:   再续跑，死循环。两种 reason 的等待条件不同，必须显式记下来。
    waiting_on: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    #: CLI 智能体在线等权限（迁移 0030）：run 仍是 running —— CLI 和 bridge 都在等，不能挂起、
    #: 也不能被当成可续跑的挂起态 —— 界面据此显示「需要你处理」。原生智能体等人是 suspended
    awaiting_user: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    #: 这个 run 当前的审批模式（迁移 0022）：建 run 时取自会话，计划获批时更新，续跑与接管时
    #: 从这里读。子 run 记的是派活那一刻父 run 的模式。NULL = 旧数据，按智能体默认
    approval_mode: Mapped[str | None] = mapped_column(String(8), nullable=True)
    error_kind: Mapped[str | None] = mapped_column(String(48), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_seq: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    step_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    input_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    output_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    cache_read_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    # 网关在 usage.output_tokens_details.thinking_tokens 上报（实测可用）
    thinking_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    total_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    #: 租约（迁移 0018，横向扩展设计 §4）：哪个执行器实例持有它、续到什么时候。
    #: ★ 只对「有进程在跑」的 run 有意义；挂起与终态时清掉租约。
    #:   owner 为空而 status=running = 被主动交接，等别的实例的兜底任务抢走。
    owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 进入排队的时刻（迁移 0038）：建 run、续跑放回排队时写，被抢到时清掉。兜底任务只碰
    #: 排队超过 5 秒的，免得和请求那条路抢（design-run-dispatch.html 原理 2）
    queued_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 被接管（交接或租约过期）的次数 —— 频繁接管 = 实例在频繁崩溃。
    takeovers: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("run_uuid", name="uk_run_uuid"),
        Index("ix_run_thread", "thread_uuid", text("created_at DESC")),
        Index("ix_run_parent", "parent_run_uuid"),
        Index("ix_run_root", "root_run_uuid"),
        Index("ix_run_queued", "status", "queued_at"),
        Index("ix_run_status_lease", "status", "lease_until"),
        Index(
            "ix_run_active",
            "status",
            postgresql_where=text("status IN ('queued','running','suspended')"),
        ),
        CheckConstraint(
            "status IN ('queued','running','succeeded','failed','cancelled',"
            "'interrupted','suspended')",
            name="status_enum",
        ),
    )


class RunEvent(TenantOwned, Base):
    """轨迹事件归档。Redis Stream 是实时通道，这里是历史（文档 §10.2）。

    ★ 主键是 `(thread_id, thread_seq)` 而不是 `(run_id, seq)`（迁移 0011）。
      订阅单位从 run 换成 thread 之后，回放的查询是「这个会话里 thread_seq
      之后的事件」—— 跨 run 的，包括子 run 的。按 run 查轨迹仍然支持，靠
      `run_id` 上的普通索引。

    ★ `message.delta` 不进这张表（见 executor 的 _ARCHIVED 过滤）。delta 的
      价值是实时打字效果；回放历史时正文来自 message.completed 一次到位。
      不滤的话一个长会话能到几十万行，而其中绝大多数永远不会被读。
    """

    __tablename__ = "run_event"

    id: Mapped[int] = _pk()
    event_uuid: Mapped[UUID] = _logical_key()
    #: 事件流归属的会话 = 根会话（Thread.stream_thread_id）。子 run 的事件
    #: 写的是**父会话**的 thread_id —— 这是「一个会话一条流」的落地。
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 会话内单调递增（契约规则 2 的新口径）。由 Redis INCR 分配，见 EventRelay。
    thread_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: run 内单调递增。过渡期前端仍用它做游标；thread 流切换后只剩诊断价值。
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    type: Mapped[str] = mapped_column(String(48), nullable=False)
    depth: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    data: Mapped[dict] = mapped_column(JSONType, nullable=False)

    __table_args__ = (
        UniqueConstraint("event_uuid", name="uk_run_event_uuid"),
        #: 一条会话流一个序号一条
        UniqueConstraint("thread_uuid", "thread_seq", name="uk_run_event_stream"),
        Index("ix_run_event_run", "run_uuid", "seq"),
    )


class RunState(TenantOwned, Base):
    """run 的图状态里 message 表装不下的部分（迁移 0028）。一个 state 键一行。

    ★ 为什么要存：Atlas 不用 checkpointer，每段从 message 表重建图的 state ——
      messages 以外的字段（todos）不落库的话，挂起续跑、被接管之后就没了。
    ★ 作用域是 run：只在同一个 run 的段与段之间带回；新的 run 读不到任何行，从空开始。
    ★ 一个键一行而不是一个字段一列：后面还有别的 state 要存，加键不用迁移；
      各键由各自的来源写，互不覆盖。
    """

    __tablename__ = "run_state"

    id: Mapped[int] = _pk()
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 图 state 里的字段名，原样作为图的输入交回（如 "todos"）
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[Any] = mapped_column(JSONType, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    #: 一个 run 的一个字段一行
    __table_args__ = (UniqueConstraint("run_uuid", "key", name="uk_run_state_key"),)


class RunFile(TenantOwned, Base):
    """虚拟文件系统产物。MVP 直接入库；>1MB 时改对象存储（风险 R9）。"""

    __tablename__ = "run_file"

    id: Mapped[int] = _pk()
    run_file_uuid: Mapped[UUID] = _logical_key()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    # 同理：它是 ix_run_file_thread 的一部分
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("run_file_uuid", name="uk_run_file_uuid"),
        Index("ix_run_file_thread", "thread_uuid", "path", text("created_at DESC")),
    )


class Approval(TenantOwned, Base):
    """人工确认（文档 §12.2）。拒绝不终止 run，作为工具结果回给 agent。"""

    __tablename__ = "approval"

    id: Mapped[int] = _pk()
    approval_uuid: Mapped[UUID] = _logical_key()
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False)
    args: Mapped[dict] = mapped_column(JSONType, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    #: 触发这次审批的工具调用（迁移 0012）。审计用 —— approval.id 本身就由
    #: (run_id, tool_call_id) 派生，存一份省去排查时反推。
    tool_call_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    #: 迁移 0022（doc/native-approval-mode-design.html）：
    #:   kind     tool = 工具调用的确认；plan = 规划模式提交的计划
    #:   source   为什么问：manual_mode / plan_mode / auto_uncertain（没有配置判断器）/
    #:            judge_failed（判断器出错）
    #:   reason   给用户看的一句话
    #:   outcome  决策带回的附加信息：{"mode": 计划审批选的执行模式, "feedback": 拒绝原因}
    #: 迁移 0034：execution_modes  计划审批登记时允许的执行模式。做决定时按它校验 —— 不再回头查
    #:   智能体版本，作者之后收窄了配置，这次计划也按提交那一刻的范围
    kind: Mapped[str] = mapped_column(String(8), nullable=False, server_default="tool")
    source: Mapped[str | None] = mapped_column(String(24), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    execution_modes: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    decided_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("approval_uuid", name="uk_approval_uuid"),
        #: 一个调用至多一件事（迁移 0032）。原生和 CLI 的 approval_uuid 都由 (run, 调用 id) 派生，
        #: 重放、续跑、接管、bridge 补发都落到同一行
        UniqueConstraint("run_uuid", "tool_call_id", name="uk_approval_call"),
        #: 续跑前查待决事项
        Index("ix_approval_run_status", "run_uuid", "status"),
        CheckConstraint(
            "status IN ('pending','approved','rejected','expired')", name="status_enum"
        ),
    )


class ThreadContext(TenantOwned, Base, TimestampMixin):
    """会话的上下文状态（聚合根 ThreadContext，迁移 0033），一个会话一行。

    见 c4-model/agent/code-native-runtime-context.html。摘要替换掉覆盖边界之前的消息（§7.4）：
    message 表不受影响 —— 模型视角被压缩，用户视角完整保留。

    ★ 原先挂在 thread 上；thread 同时放着标题、审批模式、记忆开关、凭据档案、来源应用，
      这四项只有上下文管理读写，单独成表，归属清楚。
    """

    __tablename__ = "thread_context"

    id: Mapped[int] = _pk()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 当前摘要与它覆盖到哪里：两者同时有或同时没有
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_upto: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    compact_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    #: 自动压缩连续失败次数（熔断用，上下文管理设计 §7）；压缩成功清零
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    def record_compaction(self, summary: str, upto: datetime) -> None:
        """压缩成功：摘要覆盖到 upto，次数加一，熔断计数清零。"""
        self.summary, self.summary_upto = summary, upto
        self.compact_count = (self.compact_count or 0) + 1
        self.failure_count = 0

    def record_failure(self, failures: int) -> None:
        """自动压缩连续失败了几次（熔断由引擎按它判）。"""
        self.failure_count = failures

    __table_args__ = (
        #: 一个会话一行
        UniqueConstraint("thread_uuid", name="uk_thread_context_thread"),
        CheckConstraint("(summary IS NULL) = (summary_upto IS NULL)", name="summary_pair"),
    )


class CliSession(TenantOwned, Base, TimestampMixin):
    """CLI 会话的接续信息（聚合根 CliSession，迁移 0031）。

    见 c4-model/agent/code-cli-runtime-link.html。

    一个会话一行：CLI 自己的会话 id（open 时恢复用）、连着的是哪个 bridge 实例、已确认到哪个
    序号。序号是会话级的，跨连接、跨轮连续；换实例接管时，接手的 server 据此 attach 回去、
    从确认点之后补发，那一轮在 Pod 里一直在跑，工具不会重复执行。

    ★ 原先一半在 thread 上（external_session_id）、一半在 run 上（acp_bridge_instance /
      acp_acked_seq）：会话级的东西放在 run 上，执行记录就带着运行时私有的字段。
    """

    __tablename__ = "cli_session"

    id: Mapped[int] = _pk()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    agent_session_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    bridge_instance: Mapped[str | None] = mapped_column(String(64), nullable=True)
    acked_seq: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    #: 一个会话一行
    __table_args__ = (UniqueConstraint("thread_uuid", name="uk_cli_session_thread"),)


class SkillUsageDaily(TenantOwned, Base):
    """技能的使用量，按天汇总（技能 / MCP 设计 §7.4，迁移 0014）。

    「选中」= 模型读了 SKILL.md（skill.loaded 事件）。run 进入终态时从该 run
    的事件归档里汇总一次 —— 跨段的 run 也只算一次。

    ★ 归运行时：这是运行数据，不是配置。技能应用不知道谁在用哪个技能。
    """

    __tablename__ = "skill_usage_daily"

    id: Mapped[int] = _pk()
    day: Mapped[date] = mapped_column(Date, nullable=False)
    slug: Mapped[str] = mapped_column(String(63), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    agent_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 加载过这个技能的 run 数（同一 run 多次加载只算一次）
    loads: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    #: 其中正常结束（succeeded）的 run 数
    completed_runs: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint("day", "slug", "version", "agent_uuid", name="uk_skill_usage_daily_key"),
    )


class ThreadMemory(TenantOwned, Base):
    """会话的记忆状态（doc/memory-design.html §4.1、§5.3、§5.5、§4.5；迁移 0025）。

    一个会话一行，按需建出。随会话保存而不是放进程内存：换副本接管会话后仍然有效。

      registered_at   本会话用到的实例已在记忆服务登记归属的时刻
                      （建会话时登记；失败则下个 Run 开始时再试）
      snapshot        常驻快照：{block, catalog: {作用域: {主题: 版本}}, resident: {作用域: {主题:
                      {version, entries}}}, epoch, compact_count, built_at}。只在缓存本来就会失效、
                      或用户明确操作过时才重建（§5.3）
      known           已知版本：{作用域: {主题: 版本}} —— Agent 在上下文里看到的内容（常驻块 +
                      对话历史里的加载、写入结果）合起来是哪个版本（§5.5）
      backfill_upto   会话后补记处理到哪条消息（created_at）—— 每次只处理之后新增的内容
      backfill_seen   上次补记时会话的 updated_at：会话之后没有变化就不再扫描它
    """

    __tablename__ = "thread_memory"

    id: Mapped[int] = _pk()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    registered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    snapshot: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    known: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    backfill_upto: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    backfill_seen: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    backfill_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    backfill_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("thread_uuid", name="uk_thread_memory_thread"),)


class MemoryUserSetting(TenantOwned, Base):
    """用户级的记忆设置（§7；迁移 0025）。

    paused  暂停：两条写入路径都停止写入；已有记忆照常常驻、照常可以加载（「暂停优于删除」）
    epoch   用户在管理界面每做一次影响记忆的操作就加一：会话的常驻快照记着它，
            不一致就在下一轮刷新（§5.3「用户明确的意图，必须在下一轮生效」）
    """

    __tablename__ = "memory_user_setting"

    id: Mapped[int] = _pk()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    epoch: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("user_uuid", name="uk_memory_user_setting_user"),)


class MemoryBackfill(TenantOwned, Base):
    """一次会话后补记的结果（§4.3「下次会话开始时提示：上次会话补记了 2 条［查看］」；迁移 0025）。

    只记写入了东西（或拆分了主题）的那些。seen_at 为空 = 用户还没看过。
    written: [{scope, topic, number, content, revision}]；split: [{scope, topic, into}]
    """

    __tablename__ = "memory_backfill"

    id: Mapped[int] = _pk()
    memory_backfill_uuid: Mapped[UUID] = _logical_key()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    written: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    split: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )
    seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("memory_backfill_uuid", name="uk_memory_backfill_uuid"),
        Index("ix_memory_backfill_user", "user_uuid", "created_at"),
    )


class ServiceModel(TenantOwned, Base):
    """平台服务用哪个模型（模型管理方案设计第 9 章；迁移 0026）：会话标题、记忆补记这类不属于
    某个智能体的调用。

    每种用途一行：用模型管理平台上的哪把客户端 Key（客户端类型 + 编码，事先在平台上建好、
    分配模型）、
    用其中哪个模型。Atlas 按它取 Key，带着 Key 调模型网关。
    """

    __tablename__ = "service_model"

    #: services/service_models.PURPOSES 的键
    id: Mapped[int] = _pk()
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    client_type: Mapped[str] = mapped_column(String(64), nullable=False)
    client_code: Mapped[str] = mapped_column(String(128), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("tenant_uuid", "purpose", name="uk_service_model_purpose"),)


class Instruction(TenantOwned, Base):
    """持久指令（上下文管理设计 §10；迁移 0027，原在配置服务）：人主动写下、每轮都带给智能体的规则。

    平台（管理员维护）与用户（个人偏好）两层，一层一行。运行时每轮开始时读一次，拼在系统提示词
    之后（上下文分层的 L1），见 executor/context.py。
    ★ 与记忆的分工：指令是**必须遵守的规则**；记忆是系统观察到的事实（参考、可能过期）。
    """

    __tablename__ = "instruction"

    #: services/instruction.SCOPES
    id: Mapped[int] = _pk()
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    #: platform 为空串；user 为用户 uid
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "scope", "owner_id", name="uk_instruction_owner"),
        CheckConstraint("scope IN ('tenant','user')", name="scope_enum"),
    )


# ─────────────────────────────────────────────── 沙箱 · 基座 · 生命周期（迁移 0035）


def template_sha(text: str) -> str:
    """模板内容的 sha256。已发布内容不留原文，和 server 上的 ConfigMap 比对漂移只能靠它。"""
    return hashlib.sha256(text.encode()).hexdigest()


class SandboxTemplate(Base, TimestampMixin):
    """沙箱模板（聚合根 SandboxTemplate）：一种 Pod 安全形态，绑定一个 lifecycle server。

    见 c4-model/agent/sandbox/code-sandbox-base-lifecycle.html。只存当前内容，不留历史版本。
    version 是数据库里的最新修订；published_version 是 server 上正在生效的版本，建沙箱时记下它。
    """

    __tablename__ = "sandbox_template"

    id: Mapped[int] = _pk()
    template_uuid: Mapped[UUID] = _logical_key()
    #: CreateSpec.template 填它：只含小写字母、数字和 -
    code: Mapped[str] = mapped_column(String(63), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: 绑定的 lifecycle server 名，一个 server 只绑一个模板。地址和 API Key 来自部署配置
    server: Mapped[str] = mapped_column(String(63), nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    yaml: Mapped[str] = mapped_column(Text, nullable=False)
    published_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    published_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 模板改的是 Pod 的安全形态，要能追到人
    updated_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (
        UniqueConstraint("template_uuid", name="uk_sandbox_template_uuid"),
        UniqueConstraint("code", name="uk_sandbox_template_code"),
        UniqueConstraint("server", name="uk_sandbox_template_server"),
    )

    def revise(self, text: str, description: str | None, *, by: UUID) -> int:
        """修订只改数据库、版本加一，发布后才对新建的沙箱生效。"""
        self.yaml = text
        if description is not None:
            self.description = description
        self.version += 1
        self.updated_by_uuid = by
        return self.version

    def mark_published(self, version: int, sha: str, *, at: datetime, by: UUID) -> None:
        self.published_version, self.published_sha, self.published_at = version, sha, at
        self.updated_by_uuid = by

    def sha(self) -> str:
        return template_sha(self.yaml)


class SandboxInstance(TenantOwned, Base, TimestampMixin):
    """沙箱实例的登记（聚合根 SandboxInstance）：身份、模板版本和两个令牌。

    状态以 OpenSandbox 为准，这里只是最近一次观测，用前刷新。删沙箱时整行删除。
    ★ 令牌存 KMS 密文（atlas.sandbox-token，kms.py），只经 SandboxRuntime 的 access /
      service_token 解开取：execd 令牌不出基座，唯一出基座的是 bridge 这类服务的令牌。
    ★ 旧列（明文的 _access_token / _service_token）只在迁移到 KMS 期间读（新列为空时）：
      命令行 kms-migrate 搬到新列，下个版本删。
    """

    __tablename__ = "sandbox_instance"

    id: Mapped[int] = _pk()
    #: 对外的沙箱 id：先登记后创建，也写进标签 atlas.sandbox
    sandbox_uuid: Mapped[UUID] = _logical_key()
    #: OpenSandbox 的沙箱 id；建好回填之前为空
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    template_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 建它时模板的 published_version
    template_version: Mapped[int] = mapped_column(Integer, nullable=False)
    #: 最近一次观测到的 OpenSandbox 状态（SandboxState 的值），只作展示和粗筛
    state: Mapped[str] = mapped_column(
        String(16), nullable=False, default="Pending", server_default="Pending"
    )
    observed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: execd 令牌的 KMS 密文，不出基座
    access_token_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: bridge 这类服务的令牌的 KMS 密文；建时声明了 service_token_env 才有
    service_token_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 旧列：令牌明文。只在迁移到 KMS 期间读（新列为空时），下个版本删
    _access_token: Mapped[str | None] = mapped_column("access_token", Text, nullable=True)
    _service_token: Mapped[str | None] = mapped_column("service_token", Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("sandbox_uuid", name="uk_sandbox_instance_uuid"),
        UniqueConstraint("external_id", name="uk_sandbox_instance_external"),
        Index("ix_sandbox_instance_template", "template_uuid"),
    )

    @classmethod
    def register(
        cls,
        sandbox_uuid: UUID,
        *,
        template_uuid: UUID,
        template_version: int,
        access_token_kms: str,
        service_token_kms: str | None,
    ) -> SandboxInstance:
        """令牌已经交 KMS 加密：传进来的是密文。"""
        return cls(
            sandbox_uuid=sandbox_uuid,
            template_uuid=template_uuid,
            template_version=template_version,
            state="Pending",
            created_at=datetime.now(UTC),
            access_token_kms=access_token_kms,
            service_token_kms=service_token_kms,
        )

    @property
    def sandbox_state(self) -> SandboxState:
        return SandboxState.parse(self.state)

    @property
    def legacy_access_token(self) -> SecretStr | None:
        """旧列里的 execd 令牌（迁移期间，新列为空时才用）。"""
        return SecretStr(self._access_token) if self._access_token else None

    @property
    def legacy_service_token(self) -> SecretStr | None:
        return SecretStr(self._service_token) if self._service_token else None

    @property
    def has_service_token(self) -> bool:
        return bool(self.service_token_kms or self._service_token)

    def seal_service_token(self, ciphertext: str) -> None:
        """补上 bridge 令牌（KMS 密文）：建时没声明、后来要用的。"""
        self.service_token_kms, self._service_token = ciphertext, None

    def usable(self) -> bool:
        return self.external_id is not None and self.sandbox_state.usable

    def outdated(self, published: int | None) -> bool:
        """模板发布了更新的版本。复用时不看它：强制重建会丢掉装好的软件和后台进程。"""
        return published is not None and self.template_version < published

    def observe(self, state: SandboxState, at: datetime) -> SandboxEvent | None:
        """记下这次观测；和上次不同才产生一条 state_changed。

        每次查询都会刷新状态，照单全记会把日志刷爆。
        """
        if state.value == self.state:
            return None
        self.state, self.observed_at = state.value, at
        return self.event("state_changed", at=at)

    def event(
        self,
        event_type: str,
        *,
        at: datetime,
        reason: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> SandboxEvent:
        return SandboxEvent(
            # 对账在系统范围里写日志：租户跟着实例走，不靠上下文
            tenant_uuid=self.tenant_uuid,
            sandbox_uuid=self.sandbox_uuid,
            external_id=self.external_id,
            event_type=event_type,
            state=self.state,
            reason=reason,
            detail=detail or {},
            occurred_at=at,
        )


class SandboxEvent(TenantOwned, Base):
    """沙箱生命周期日志（领域事件 SandboxEvent）：只追加、不修改；实例删了也保留，按保留期清理。

    event_type：registered、created、launch_failed、state_changed、paused、resumed、destroyed、
    reconciled。reason 是删除原因：idle、release、orphan、manual、broken、launch_failed、reconcile。
    ★ sandbox_uuid 是逻辑引用，允许悬空；对账删掉的存量沙箱没有登记，这一列为空，靠 external_id 查。
    """

    __tablename__ = "sandbox_event"

    id: Mapped[int] = _pk()
    event_uuid: Mapped[UUID] = _logical_key()
    sandbox_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 当时的 OpenSandbox 沙箱 id：实例删了也能按它反查 K8s 和 OpenSandbox 的日志
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    #: 只展示不查询：registered 记模板 code、版本和标签快照，失败记错误信息
    detail: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("event_uuid", name="uk_sandbox_event_uuid"),
        Index("ix_sandbox_event_sandbox", "sandbox_uuid", "occurred_at"),
        Index("ix_sandbox_event_external", "external_id"),
        Index("ix_sandbox_event_time", "occurred_at"),
    )


# ─────────────────────────────────────────────── 沙箱 · 通用供给（迁移 0037）


class SandboxAccountRow(TenantOwned, Base, TimestampMixin):
    """一个人的沙箱账户（聚合根 SandboxAccount 的锚点）：只有版本号，是按人判配额时的并发锚点。

    见 c4-model/agent/sandbox/code-sandbox-provisioning.html。第一次给这个人分配沙箱时建。
    ★ 领域对象在 sandbox/provisioning/model.py；这三张表的行只在 SandboxAccountRepository 里用。
    """

    __tablename__ = "sandbox_account"

    id: Mapped[int] = _pk()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    __table_args__ = (UniqueConstraint("user_uuid", name="uk_sandbox_account_user"),)


class UserSandboxRow(TenantOwned, Base, TimestampMixin):
    """这个人名下的一个沙箱（实体 UserSandbox）。

    和基座的 sandbox_instance 一对一、共用 sandbox_uuid。

    退役完成后整行删除；历史看基座的生命周期日志 sandbox_event。
    """

    __tablename__ = "user_sandbox"

    id: Mapped[int] = _pk()
    sandbox_uuid: Mapped[UUID] = _logical_key()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 建它用的模板 code 和镜像，建好后不变
    template_code: Mapped[str] = mapped_column(String(63), nullable=False)
    image: Mapped[str] = mapped_column(String(255), nullable=False)
    #: creating / ready / retiring
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="creating", server_default="creating"
    )
    ready_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 共享键：相同的业务可以共用这个沙箱（业务类型|模板|镜像|业务给的键）；NULL = 独占
    share_key: Mapped[str | None] = mapped_column(String(512), nullable=True)

    __table_args__ = (
        UniqueConstraint("sandbox_uuid", name="uk_user_sandbox_uuid"),
        Index("ix_user_sandbox_user", "user_uuid"),
    )


class SandboxBindingRow(TenantOwned, Base):
    """沙箱正在服务的业务（实体 SandboxBinding）。解绑、退役时删除；只增删、不修改。

    ★ (biz_type, biz_id) 唯一：一个业务至多绑一个沙箱，由唯一约束兜底（不靠分布式锁）。
    ★ (sandbox_uuid, slot) 唯一：共享的沙箱里槽位号不重复（分配在账户聚合里做，唯一约束兜底）。
    """

    __tablename__ = "sandbox_binding"

    id: Mapped[int] = _pk()
    binding_uuid: Mapped[UUID] = _logical_key()
    sandbox_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: native / cli_agent
    biz_type: Mapped[str] = mapped_column(String(16), nullable=False)
    #: 原生是工作区所属根会话的 uuid，CLI Agent 是 CLI Agent 会话的 uuid
    biz_id: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    bound_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )
    #: 沙箱内的槽位号：同一个沙箱里的业务各不相同（CLI Agent 按它分 bridge 的端口）
    slot: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint("binding_uuid", name="uk_sandbox_binding_uuid"),
        UniqueConstraint("biz_type", "biz_id", name="uk_sandbox_binding_biz"),
        UniqueConstraint("sandbox_uuid", "slot", name="uk_sandbox_binding_slot"),
        Index("ix_sandbox_binding_sandbox", "sandbox_uuid"),
    )


class SandboxExecution(TenantOwned, Base, TimestampMixin):
    """执行账本（命令执行领域的 ExecutionLedger）：哪一次工具调用对应沙箱里哪条命令（迁移 0040）。

    ★ 先记后提交：提交之前落一行（cmd_id 为空 = 提交中），拿到命令 id 再补上。实例死在两者之间时，
      接手的实例重放看到「提交中」就不再提交、回「结果未知」—— 宁可让模型多查一次，也不能跑两遍。
    ★ 在库里不在 Redis：它是接管时不重跑的唯一依据，要持久。随会话删除（ThreadRepository.delete）。
    """

    __tablename__ = "sandbox_execution"

    id: Mapped[int] = _pk()
    execution_uuid: Mapped[UUID] = _logical_key()
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    tool_call_id: Mapped[str] = mapped_column(String(128), nullable=False)
    sandbox_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: execd 的命令 id；空 = 提交中（请求可能已经到了 execd，命令可能已经开跑）
    cmd_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    __table_args__ = (
        UniqueConstraint("execution_uuid", name="uk_sandbox_execution_uuid"),
        UniqueConstraint("run_uuid", "tool_call_id", name="uk_sandbox_execution_call"),
    )


class BrowserLogin(TenantOwned, Base, TimestampMixin):
    """一个人在一个站点上的登录态（浏览器 · 登录态领域的聚合根 SiteLogin，迁移 0046）。

    c4-model/agent/browser/code-browser-login.html。

    ★ 只存密文：这个站点的 cookie 和本地存储（AES-256-GCM，附加数据绑定人和站点）。明文不落库、
      不进日志；挪到别人名下或改了站点就解不开。
    ★ 只用更新的覆盖：写入是带条件的 upsert（库里的 captured_at 更早才写），两个沙箱前后导出同一个
      站点、异步刷新晚于交还时的保存落库，都不会让旧的盖掉新的。
    """

    __tablename__ = "browser_login"

    id: Mapped[int] = _pk()
    login_uuid: Mapped[UUID] = _logical_key()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 可注册域名，如 taobao.com
    site: Mapped[str] = mapped_column(String(253), nullable=False)
    sealed: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    #: 从浏览器里导出的时间：只用更新的覆盖
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    #: 导出时所在的会话（排查用）
    captured_from: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: cookie 里最晚的过期时间；有会话 cookie（没有过期时间）时为空
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("login_uuid", name="uk_browser_login_uuid"),
        UniqueConstraint("user_uuid", "site", name="uk_browser_login_site"),
    )


class BrowserHostRow(TenantOwned, Base, TimestampMixin):
    """哪些沙箱是浏览器宿主（浏览器 · 宿主领域的 HostRegistry，迁移 0046）。

    c4-model/agent/browser/code-browser-host.html。

    ★ 退役前只拿得到 sandbox_uuid：要靠这张表知道它是不是浏览器宿主、属于谁 —— 看镜像名会在
      管理员换镜像版本后认错。沙箱建好、守护拉起后登记，退役前导出完注销。
    """

    __tablename__ = "browser_host"

    id: Mapped[int] = _pk()
    host_uuid: Mapped[UUID] = _logical_key()
    #: 宿主沙箱（通用供给的 user_sandbox.sandbox_uuid）
    sandbox_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 沙箱的主人，也是登录态的主人
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: native | cli
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    #: 守护拉起的时间
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    #: 最近一次导出登录态的时间
    exported_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("host_uuid", name="uk_browser_host_uuid"),
        UniqueConstraint("sandbox_uuid", name="uk_browser_host_sandbox"),
        Index("ix_browser_host_user", "user_uuid"),
        CheckConstraint("kind IN ('native','cli')", name="browser_host_kind_enum"),
    )


# ──────────────────────────── 容量（迁移 0048，c4-model/agent/code-capacity.html）


class TenantCapacityRow(TenantOwned, Base):
    """租户份额（聚合根 TenantCapacity）：运营中心经运营接口定。没有行 = 用默认份额。

    ★ 准入时在调用方的事务里 SELECT … FOR UPDATE 锁住这一行再数用量：同一个租户的认领串行，
      不会超；第一次准入时按默认份额建行（is_default = True，之后运营中心改默认份额照样跟着变）。
    """

    __tablename__ = "tenant_capacity"

    id: Mapped[int] = _pk()
    #: 同时运行的 run；空 = 不限
    running_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: 同时存在的沙箱和会话 Pod；空 = 不限
    sandboxes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: 工作空间存储；空 = 不限
    storage_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    #: 还在用默认份额（系统参数 capacity.default_*）
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("tenant_uuid", name="uk_tenant_capacity_tenant"),)


class StorageUsageRow(TenantOwned, Base):
    """一个人在对象存储里用了多少字节：上传、看工作空间时按实际大小刷新（软上限）。"""

    __tablename__ = "storage_usage"

    id: Mapped[int] = _pk()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    measured_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("tenant_uuid", "user_uuid", name="uk_storage_usage_user"),)


class Credential(TenantOwned, Base, TimestampMixin):
    """一条凭据（凭据库的聚合根 Credential，迁移 0054）。

    c4-model/agent/credentials/code-credentials-store.html。五种类型（ssh / token / password /
    env / file）、三种主体（tenant 共享 / user 人 / agent 数字员工）共用这一张表。

    ★ 原文只存 KMS 密文（atlas.credential），明文不落库；页面能看的只在 public 里。
    ★ 主体：owner_kind + owner_uuid。共享凭据的 owner_uuid 就是租户自己的 uuid（不留空：
      唯一约束里的空值各算各的，留空就挡不住共享凭据占同一个槽）。
    ★ version 每换一次原文加 1（使用记录按它区分新旧）；改动都先锁行。
    """

    __tablename__ = "credential"

    id: Mapped[int] = _pk()
    credential_uuid: Mapped[UUID] = _logical_key()
    #: tenant | user | agent
    owner_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    #: 租户 uuid / 人的 uid / 数字员工的 uid
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 数字员工所属的智能体（判谁能管）；其余为空
    agent_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: ssh | token | password | env | file
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    #: 名称；环境变量是变量名，文件是路径（~/…）
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    #: 用于哪些网站：[{source: builtin | coderepo | custom, ref}]（credentials/sites/values.py 的
    #: SiteRef）；环境变量、文件为空
    sites: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    #: 可以给页面看的：指纹、公钥、末四位、用户名、带法、非机密的变量值、备注……
    public: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    #: KMS 密文：私钥、令牌、密码、机密变量值、文件内容；非机密的环境变量为空
    sealed: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true"), default=True
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1"), default=1
    )
    created_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    def replace_secret(self, sealed: str | None, public: dict[str, Any] | None = None) -> None:
        """换机密（或清掉）：版本加一，下一轮起下发新的。"""
        self.sealed = sealed
        if public is not None:
            self.public = public
        self.version += 1

    def enable(self) -> None:
        self.enabled = True

    def disable(self) -> None:
        self.enabled = False

    __table_args__ = (
        UniqueConstraint("credential_uuid", name="uk_credential_uuid"),
        Index("ix_credential_owner", "owner_kind", "owner_uuid"),
        CheckConstraint("owner_kind IN ('tenant','user','agent')", name="owner_kind_enum"),
        CheckConstraint("kind IN ('ssh','token','password','env','file')", name="kind_enum"),
    )


class CredentialSlot(TenantOwned, Base, TimestampMixin):
    """凭据占的槽（值对象 Slot，迁移 0054）：同一主体里一个槽只能有一条，也是三级覆盖的依据。

    env:变量名、file:~/路径、ssh:主机:端口、http:主机。
    """

    __tablename__ = "credential_slot"

    id: Mapped[int] = _pk()
    credential_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 冗余自 credential，作唯一约束
    owner_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    slot: Mapped[str] = mapped_column(String(320), nullable=False)

    __table_args__ = (
        UniqueConstraint("owner_kind", "owner_uuid", "slot", name="uk_credential_slot"),
        Index("ix_credential_slot_credential", "credential_uuid"),
    )


class OwnerSetting(TenantOwned, Base, TimestampMixin):
    """主体设置（迁移 0054）：数字员工的「使用共享凭据」，没有这一行 = 开。"""

    __tablename__ = "credential_owner_setting"

    id: Mapped[int] = _pk()
    owner_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    use_shared: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true"), default=True
    )

    __table_args__ = (
        UniqueConstraint("owner_kind", "owner_uuid", name="uk_credential_owner_setting"),
    )


class CredentialEvent(TenantOwned, Base, TimestampMixin):
    """对一条凭据的一次操作（只追加，迁移 0054）。页面不显示，留作审计；凭据删了也还在。

    ★ 原文可能已经被读走，平台上停用、删除不等于作废：出事时靠这里的摘要（指纹、末四位）找到
      该去网站上吊销的那一份。
    """

    __tablename__ = "credential_event"

    id: Mapped[int] = _pk()
    event_uuid: Mapped[UUID] = _logical_key()
    credential_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    owner_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: created | updated | enabled | disabled | rotated | deleted
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    #: 名称、类型、指纹或末四位；不含原文
    summary: Mapped[str] = mapped_column(String(256), nullable=False)
    #: 操作人；系统清理为空
    actor_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    __table_args__ = (
        UniqueConstraint("event_uuid", name="uk_credential_event_uuid"),
        Index("ix_credential_event_owner", "owner_kind", "owner_uuid", "created_at"),
    )


class HostTrust(TenantOwned, Base, TimestampMixin):
    """一个租户里，一台非内置 SSH 主机记住的主机公钥（网站领域的聚合根，迁移 0054）。

    c4-model/agent/credentials/code-credentials-sites.html。第一次在这个租户里用到时连过去取一次、
    记住（ssh 的「第一次连接就信任」），每天复查；取到的不一样就标 changed，新取到的放 pending_keys
    等人确认，下发时暂停这台主机的 SSH。
    """

    __tablename__ = "credential_host_trust"

    id: Mapped[int] = _pk()
    host: Mapped[str] = mapped_column(String(253), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("22"))
    #: 记住的主机公钥，known_hosts 格式，一行一把
    keys: Mapped[str] = mapped_column(Text, nullable=False)
    #: 每把的 SHA256 指纹
    fingerprints: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    #: trusted | changed
    state: Mapped[str] = mapped_column(String(16), nullable=False, server_default="trusted")
    #: 身份变了时新取到的，等确认
    pending_keys: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    accepted_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "host", "port", name="uk_credential_host_trust"),
        CheckConstraint("state IN ('trusted','changed')", name="state_enum"),
    )

    @property
    def trusted(self) -> bool:
        return self.state == "trusted"

    def unchanged(self, at: datetime) -> None:
        """复查取到的还是原来那几把（也可能是变过又变回来了，比如换回了原来的机器）。"""
        self.checked_at, self.state, self.pending_keys = at, "trusted", None

    def changed(self, new_keys: str, at: datetime) -> None:
        """身份变了：记着新取到的，等人确认；期间暂停它的 SSH。"""
        self.checked_at, self.state, self.pending_keys = at, "changed", new_keys

    def accept(self, keys: str, fingerprints: list[str], by: UUID, at: datetime) -> None:
        """人确认是重装、迁移：改用新的。"""
        self.keys, self.fingerprints, self.accepted_by_uuid = keys, fingerprints, by
        self.unchanged(at)


class CredentialUsage(TenantOwned, Base, TimestampMixin):
    """使用记录：一条凭据的一个版本被哪个根会话拿到过（下发领域，迁移 0054）。

    c4-model/agent/credentials/code-credentials-delivery.html。同一条凭据、同一个版本、同一个根
    会话只记一行，last_at 一小时内不重复更新。记在取的时候（不是写进沙箱的时候）：宁多勿少。
    """

    __tablename__ = "credential_usage"

    id: Mapped[int] = _pk()
    credential_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    root_thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    first_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    last_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "credential_uuid", "version", "root_thread_uuid", name="uk_credential_usage"
        ),
        Index("ix_credential_usage_last", "credential_uuid", "last_at"),
    )


class KeyRegistration(TenantOwned, Base, TimestampMixin):
    """一把 SSH 密钥在一个代码仓库实例上的登记（代码仓库账号领域的聚合根，迁移 0053）。

    凭据 · 代码仓库账号领域（c4-model/agent/credentials/code-credentials-repo.html）。coderepo 不记
    登记：公钥加到实例账号上以后，实例返回的公钥 id 由这里记着；密钥删了、换了，按它去删实例上的
    旧公钥。

    ★ 密钥删了、coderepo 连不上时这一行留着（delete_pending），维护任务每小时再删一次；
      实例上已经没了也算删掉。
    """

    __tablename__ = "credential_repo_key"

    id: Mapped[int] = _pk()
    registration_uuid: Mapped[UUID] = _logical_key()
    #: 哪把 SSH 密钥（credential.credential_uuid）；凭据删了、登记待删除时仍保留
    credential_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 密钥的主体（人或数字员工）：调 coderepo 时路径里的 uid
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 登记的是密钥的哪个版本（换一对新的后版本加 1）
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    #: coderepo 的实例 id，以及登记时的实例名、账号用户名（只用来显示）
    instance_id: Mapped[str] = mapped_column(String(64), nullable=False)
    instance_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    username: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    #: 实例上的公钥 id；删除时按它删
    remote_key_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: registered | failed | delete_pending
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    #: 最近一次失败的原因
    error: Mapped[str | None] = mapped_column(String(256), nullable=True)
    #: 最近一次操作的人：补删、重试时用他的身份调 coderepo
    actor_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (
        UniqueConstraint("registration_uuid", name="uk_credential_repo_key_uuid"),
        UniqueConstraint(
            "credential_uuid", "version", "instance_id", name="uk_credential_repo_key"
        ),
        Index("ix_credential_repo_key_owner", "owner_uuid"),
        Index("ix_credential_repo_key_state", "state"),
        CheckConstraint("state IN ('registered','failed','delete_pending')", name="state_enum"),
    )

    def registered(self, remote_key_id: str) -> None:
        self.state, self.error, self.remote_key_id = "registered", None, remote_key_id

    def failed(self, reason: str) -> None:
        self.state, self.error = "failed", reason[:256]

    def delete_pending(self, reason: str) -> None:
        """实例上还没删掉：留着这一行，维护任务每小时再删一次。"""
        self.state, self.error = "delete_pending", reason[:256]
