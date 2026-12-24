"""运营库的表（c4-model/opscenter/code-accounts.html、code-tenants.html 的表结构）。

只存运营中心自己的东西：运营审计、租户操作的进度、自助注册的设置与记录（code-signup.html）。运营人员的账号、
角色、授权都在用户中心。租户名单、应用目录、份额、系统参数都留在用它们的系统里，这里不存一份。

★ 主键约定：id 自增，只在库内用；xxx_uuid 是逻辑主键，引用和接口都用它。不建外键，引用由代码维护。
★ 时间一律 UTC。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from atlas_base import utcnow
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

__all__ = [
    "AuditEntry",
    "Base",
    "OperationStep",
    "SignupCounter",
    "SignupRecord",
    "SignupSettingsRow",
    "TenantOperation",
]

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _id() -> Mapped[int]:
    return mapped_column(BigInteger, primary_key=True, autoincrement=True)


# ───────────────────────────── 运营审计


class AuditEntry(Base):
    """运营审计：只追加。detail 只放参数摘要，不放密码、临时密码、密钥。"""

    __tablename__ = "ops_audit"

    id: Mapped[int] = _id()
    audit_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    #: 用户中心里的用户（系统租户的人）；后台任务自动发起时为空
    operator_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    #: 写入时的名字快照：账号停用后审计里照样看得懂
    operator_name: Mapped[str | None] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    #: 模块的数据编码（OpsTenant、OpsMcp……）；升级前的记录为空
    module: Mapped[str | None] = mapped_column(String(32))
    #: 对象：系统编码、租户企业代码、应用等
    target: Mapped[str | None] = mapped_column(String(200))
    tenant_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    #: OK | FAILED；跨系统的操作结束后补记
    result: Mapped[str | None] = mapped_column(String(16))
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    __table_args__ = (
        Index("ix_ops_audit_at", text("at DESC")),
        Index("ix_ops_audit_tenant", "tenant_uuid", text("at DESC")),
        Index("ix_ops_audit_module", "module", text("at DESC")),
    )


# ───────────────────────────── 租户操作

#: 对租户做什么。SETUP = 补做初始化
type OperationKind = Literal["OPEN", "SUSPEND", "RESUME", "CLOSE", "BACKFILL", "SETUP"]
#: VOID = 作废：自助注册的第一步确认用户中心没建成
type OperationStatus = Literal["RUNNING", "DONE", "VOID"]


class Initiator(StrEnum):
    """谁发起的操作。"""

    OPERATOR = "OPERATOR"
    #: 自助注册：没有运营人员（requested_by 为空）
    SIGNUP = "SIGNUP"


class TenantOperation(Base):
    """对一个租户的一次操作：开通、停用、恢复、关闭。步骤在 ops_operation_step。

    ★ 同一个租户同一时间只有一个进行中的操作（部分唯一索引兜底）。
    ★ 推进时抢租约（lease_owner / lease_until）：多个实例不会同时推进同一个操作。
    """

    __tablename__ = "ops_tenant_operation"

    id: Mapped[int] = _id()
    operation_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    #: 用户中心的租户 uuid（开通时由运营中心先生成）
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    #: 企业代码快照：租户删了以后记录里还看得懂
    tenant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[OperationKind] = mapped_column(String(16), nullable=False)
    status: Mapped[OperationStatus] = mapped_column(String(16), default="RUNNING", nullable=False)
    #: Initiator
    initiator: Mapped[str] = mapped_column(
        String(16), default="OPERATOR", server_default="OPERATOR", nullable=False
    )
    reason: Mapped[str | None] = mapped_column(String(200))
    #: 步骤要用的参数（开通：建租户的请求、各系统的创建参数、初始化开关；补建：哪个系统；
    #: 补做初始化：初始化开关、企业基本信息）。不含任何密码
    params: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    requested_by: Mapped[UUID | None] = mapped_column(UUIDType)
    requested_by_name: Mapped[str | None] = mapped_column(String(32))
    #: 「发起」那条审计：操作结束时补记结果
    audit_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    def finish(self) -> None:
        """全部步骤做完了。"""
        self._end("DONE")

    def void(self) -> None:
        """有一步被明确拒绝，整个操作作废。"""
        self._end("VOID")

    def _end(self, status: OperationStatus) -> None:
        self.status, self.finished_at = status, utcnow()
        self.lease_owner = self.lease_until = None

    __table_args__ = (
        CheckConstraint(
            "kind IN ('OPEN','SUSPEND','RESUME','CLOSE','BACKFILL','SETUP')", name="kind_enum"
        ),
        CheckConstraint("status IN ('RUNNING','DONE','VOID')", name="status_enum"),
        CheckConstraint("initiator IN ('OPERATOR','SIGNUP')", name="initiator_enum"),
        Index(
            "uq_ops_tenant_operation_running",
            "tenant_uuid",
            unique=True,
            postgresql_where=text("status = 'RUNNING'"),
        ),
    )


class StepStatus(StrEnum):
    """FAILED 不是终态：到了 next_attempt_at 会再做。"""

    PENDING = "PENDING"
    DONE = "DONE"
    FAILED = "FAILED"


class StepAction(StrEnum):
    """一步要对系统做的事，和运营接口契约一一对应。"""

    # 用户中心
    CREATE_TENANT = "CREATE_TENANT"
    #: 只出现在自助注册里：第一步没等到回答，后台手里没有密码，不能再建，只问建没建成
    CONFIRM_TENANT = "CONFIRM_TENANT"
    BLOCK = "BLOCK"
    UNBLOCK = "UNBLOCK"
    DELETE_TENANT = "DELETE_TENANT"
    # 各系统
    CREATE = "CREATE"
    #: 分批：没删完就再做一批
    DELETE = "DELETE"
    # ★ 升级前排好的步骤（各系统改成只有创建、删除之前）：照新契约做完，不再新排
    SET_QUOTA = "SET_QUOTA"
    INSTALL_SKILLS = "INSTALL_SKILLS"
    SUSPEND = "SUSPEND"
    RESUME = "RESUME"
    PURGE = "PURGE"


class OperationStep(Base):
    """操作里的一步：对哪个系统做什么。step_uuid 同时是调对方的幂等键。

    FAILED 不是终态：到了 next_attempt_at 会再做。rejected = 对方明确拒绝（前置条件不满足），
    退避更长、界面标红。
    """

    __tablename__ = "ops_operation_step"

    id: Mapped[int] = _id()
    step_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    operation_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    system: Mapped[str] = mapped_column(String(32), nullable=False)
    #: StepAction
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    #: StepStatus
    status: Mapped[str] = mapped_column(String(16), default=StepStatus.PENDING, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    rejected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    #: 对方返回的摘要（如删了多少条），不含任何租户内容
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    __table_args__ = (
        CheckConstraint("status IN ('PENDING','DONE','FAILED')", name="status_enum"),
        Index("ix_ops_operation_step_due", "status", "next_attempt_at"),
    )


# ───────────────────────────── 自助注册（c4-model/opscenter/code-signup.html）


class SignupSettingsRow(Base):
    """注册设置：全平台只有一行（迁移时建好，默认关）。保存时按 version CAS。"""

    __tablename__ = "ops_signup_settings"

    id: Mapped[int] = _id()
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    #: 注册方案：应用、是否全员可用、名额、有效期、各系统份额、是否装默认技能
    plan: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    #: 限频和每天封顶
    limits: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    #: 运营人员加的保留企业代码（内置的写在代码里）
    reserved_codes: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    terms_url: Mapped[str | None] = mapped_column(String(512))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by: Mapped[UUID | None] = mapped_column(UUIDType)
    updated_by_name: Mapped[str | None] = mapped_column(String(32))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class SignupRecord(Base):
    """一次自助注册：注册了哪个企业、从哪个 IP、对应哪次开通操作。

    ★ 状态不存，按开通操作算（作废 / 开通中 / 可以进入 / 已完成）。没有密码列；回执只存 SHA-256。
    ★ 用户中心拒绝（企业代码被占用、密码不合规……）时不留记录。
    """

    __tablename__ = "ops_signup_record"

    id: Mapped[int] = _id()
    signup_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    #: 开通时运营中心先生成的租户 uuid
    tenant_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 企业代码、企业名快照
    tenant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str] = mapped_column(String(64), nullable=False)
    #: 首个管理员的账号
    admin_account: Mapped[str] = mapped_column(String(32), nullable=False)
    #: 这次开通的操作（ops_tenant_operation）；状态按它算
    operation_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 来源 IP（网关写的 X-Forwarded-For 第一段）
    ip: Mapped[str] = mapped_column(String(45), nullable=False)
    #: 回执的 SHA-256：原文只交给提交的那个页面一次
    receipt_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        Index("ix_ops_signup_record_created", "created_at"),
        Index("ix_ops_signup_record_ip", "ip", "created_at"),
    )


class SignupCounter(Base):
    """限频计数：同一 IP、同一种、同一个时间窗一行，upsert 加一。超过一天的由清理任务删。"""

    __tablename__ = "ops_signup_counter"

    id: Mapped[int] = _id()
    ip: Mapped[str] = mapped_column(String(45), nullable=False)
    #: CHECK_CODE（查企业代码，按分钟）| SUBMIT（提交，按小时）
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    window_start: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    hits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        UniqueConstraint("ip", "kind", "window_start", name="uk_ops_signup_counter_window"),
    )
