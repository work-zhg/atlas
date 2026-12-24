"""模型平台的表（agent-platform/doc/design/model-gateway-design.html）。

    gw_model       模型：对外的名字、能力（支持的接口、登记的参数）、价格、是否启用
    gw_account     账号：对接一个供应商接口的凭据（地址、加密的密钥、出网方式）
    gw_route       线路：模型 → 某个账号里的某个上游模型（优先级、权重、参数写法）
    gw_param_style 参数写法：通用参数的每个取值写成上游请求里的哪段 JSON（平台级，运营维护）
    gw_api_key     API Key：用户 Key（本人申请）与客户端 Key（应用创建，管理员分配模型）
    gw_model_call  调用记录：网关每次调用一条，只追加，按月分区
    gw_audit       平台自己的操作日志（不记 Key 原文）

★ 除了平台级的市场模型、参数写法，都是租户表（TenantOwned）：查询按当前租户自动过滤
  （atlas_tenancy）。

★ 自增 id + uuid 逻辑主键；关联与 API 一律用 uuid（字段名 xxx_uuid）。不建外键。
★ 表名带 gw_ 前缀：model_* 和 pydantic 的保留前缀撞名，ORM 类名也就不能叫 Model。
★ 模型名 = 调用时传的 model = 用户中心里的数据标识：租户内不能重名、不能改。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import JSONType, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "pk": "pk_%(table_name)s",
}

VISIBILITIES = ("public", "private")
EGRESS = ("direct", "proxy")
KEY_TYPES = ("user", "client")
KEY_STATUSES = ("pending", "active", "blocked")


#: public = 所有人可选，不判权；private = 授权给用户或部门后才能选
type Visibility = Literal["public", "private"]
type KeyType = Literal["user", "client"]
#: pending = 客户端 Key 还没分配模型
type KeyStatus = Literal["pending", "active", "blocked"]
#: 市场模型：上架中 / 已下架（已添加的照常用）/ 已停用（所有企业马上不能用）
type MarketStatus = Literal["listed", "delisted", "disabled"]
#: 市场模型怎么到这个企业的：开通时默认添加 / 企业自己添加 / 运营提供 / 由自己登记的转来
type AdoptionSource = Literal["OPEN_DEFAULT", "TENANT", "OPS_OFFER", "MIGRATED"]
type CallStatus = Literal["ok", "error", "interrupted"]


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _Row:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class GwModel(TenantOwned, _Row, Base):
    __tablename__ = "gw_model"

    #: 模型名：调用时传的 model；租户内唯一，不能改
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    #: 停用：调用立即报「模型已停用」，Key 里保留
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    #: 对调用方承诺的能力（kernel.ModelCaps）：支持的接口、登记的参数、看图、工具、上下文、最大输出
    caps: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    #: 对内统一价（kernel.Price）：元 / 百万 token；空 = 不计费
    price: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    visibility: Mapped[Visibility] = mapped_column(String(16), default="private", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    __table_args__ = (
        CheckConstraint("visibility IN ('public','private')", name="visibility"),
        UniqueConstraint("tenant_uuid", "name", name="uq_gw_model_tenant_uuid_name"),
    )


class GwAccount(TenantOwned, _Row, Base):
    """账号：对接一个供应商接口的凭据。一个供应商可以有多个账号（公司账号、备用账号）。"""

    __tablename__ = "gw_account"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    #: 供应商（provider.spec.PROVIDERS 的名字）
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    #: 按格式登记的地址 {"anthropic": url, "openai": url}：两种都有时挑和入口格式相同的
    endpoints: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict, nullable=False)
    #: 密钥的 KMS 密文（密钥 model.account，kms.py）；自部署可以没有
    secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 旧列：本地信封加密的密钥（crypto.SecretCipher）。只在迁移到 KMS 期间读（新列为空时），
    #: 命令行 kms-migrate 搬到 secret_kms；下个版本删掉
    secret_cipher: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 密钥末 4 位（界面只显示它）
    secret_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    #: direct / proxy（海外供应商经出网代理）
    egress: Mapped[str] = mapped_column(String(16), default="direct", nullable=False)
    #: 等第一段内容的超时（秒）；空 = 网关默认
    first_content_timeout_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: 余额低于它就提醒模型管理员；空 = 不提醒
    balance_alert: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    remark: Mapped[str] = mapped_column(Text, default="", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    #: 最近一次查到的余额（能查余额的供应商，各家币种原样）
    balance: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    balance_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 最近一次检查（测试连接、定期检查）的时间和失败原因（成功为空）
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    check_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    __table_args__ = (
        CheckConstraint("egress IN ('direct','proxy')", name="egress"),
        UniqueConstraint("tenant_uuid", "name", name="uq_gw_account_tenant_uuid_name"),
    )


class GwRoute(TenantOwned, _Row, Base):
    """线路：模型 → 某个账号里的某个上游模型。先用优先级数字小的，同一优先级按权重分会话。"""

    __tablename__ = "gw_route"

    model_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    account_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    #: 供应商那边真实的模型名
    upstream_model: Mapped[str] = mapped_column(String(200), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    weight: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    #: 参数写法（gw_param_style.code）：通用参数按它写成这条线路上游的字段
    param_style: Mapped[str] = mapped_column(String(64), default="standard", nullable=False)

    __table_args__ = (
        CheckConstraint("weight > 0", name="weight"),
        UniqueConstraint("model_uuid", "account_uuid", "upstream_model", name="uq_gw_route_target"),
    )


class GwApiKey(TenantOwned, _Row, Base):
    """一把 API Key：调用凭据，决定能用哪些模型、限额多少。

    用户 Key：本人建，一人可以多把（Cursor、Claude Code、脚本各一把，用 label 区分）；
              从「公有 + 授权给自己或所在部门的私有」里选模型。
              只存摘要，原文只在创建、重置时给一次。
    客户端 Key：client_type + client_code 在租户内唯一，应用调接口创建或管理员在页面上建，管理员分配
              模型、不看授权。原文交 KMS 加密保存（应用要取原文，kms.py）。

    status   pending  客户端 Key 刚创建、还没分配模型
             active   正常
             blocked  管理员（或本人）停用
    ★ models 存勾选的；effective_models 是管理平台按授权、模型是否存在和启用算好的「此刻能用的」，
      网关只认它。授权收回、模型删除时重算；失效的在页面标出来，下次保存时移除。
    """

    __tablename__ = "gw_api_key"

    key_type: Mapped[KeyType] = mapped_column(String(16), nullable=False)
    #: 用户 Key 的持有人（用户中心 uid）
    user_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 客户端类型（Agent、Service ……）与编码（智能体 id ……）
    client_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    #: 展示用的名字：用户 Key 是持有人姓名，客户端 Key 是对象名称（随对象改名同步）
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    #: 一把 Key 的用途名（Cursor、Claude Code……）
    label: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    #: 勾选的模型（模型名）
    models: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    #: 此刻能用的模型（网关只认它）
    effective_models: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    status: Mapped[KeyStatus] = mapped_column(String(16), nullable=False)
    #: 客户端 Key 原文的 KMS 密文（密钥 model.client-key，kms.py）。用户 Key：空（只存摘要）
    secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 旧列：本地加密的原文（v1:…，更早的可能是明文）。只在迁移到 KMS 期间读（新列为空时），
    #: 命令行 kms-migrate 搬到 secret_kms；下个版本删掉
    secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: 原文的摘要（sha256 十六进制）：网关只按它认 Key，内存里没有原文
    secret_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 原文末 4 位（界面上显示）
    secret_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    #: 客户端 Key 重置后，旧的再保留到 prev_until（正在跑的会话不断）
    prev_digest: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    prev_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 限额，都可以不设：月预算（元，软上限）、每分钟请求数、有效期
    monthly_budget: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    rpm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 管理员给个人 Key 定的上限：本人只能在里面改（keys.py · KeyLimits.within）。客户端 Key 不用
    cap_monthly_budget: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    cap_rpm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cap_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 停用的原因（持有人在「我的 Key」里能看到）
    block_reason: Mapped[str] = mapped_column(String(200), default="", nullable=False)

    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    #: 最近一次生成原文的时间（生成、重置）
    rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        CheckConstraint("key_type IN ('user','client')", name="key_type"),
        CheckConstraint("status IN ('pending','active','blocked')", name="status"),
        CheckConstraint(
            "(key_type = 'user' AND user_uuid IS NOT NULL AND client_type IS NULL) OR "
            "(key_type = 'client' AND user_uuid IS NULL AND client_type IS NOT NULL "
            "AND client_code IS NOT NULL)",
            name="owner",
        ),
        Index("ix_gw_api_key_user", "user_uuid", postgresql_where=text("key_type = 'user'")),
        Index(
            "uq_gw_api_key_client",
            "tenant_uuid",
            "client_type",
            "client_code",
            unique=True,
            postgresql_where=text("key_type = 'client'"),
        ),
        Index(
            "uq_gw_api_key_digest",
            "secret_digest",
            unique=True,
            postgresql_where=text("secret_digest IS NOT NULL"),
        ),
    )


MARKET_STATUSES = ("listed", "delisted", "disabled")
ADOPTION_SOURCES = ("OPEN_DEFAULT", "TENANT", "OPS_OFFER", "MIGRATED")


class GwMarketModel(_Row, Base):
    """模型市场里的一个模型（c4-model/modelgateway/code-market.html）：平台级，不属于任何租户。

    对企业承诺的名字、能力、价格、每个企业的默认上限，加上只有平台知道的上游（一条）。企业添加的是
    引用（GwMarketAdoption）：换上游、停用改这一行，所有添加了它的企业马上生效。

    status   listed    上架中：能添加
             delisted  已下架：不再给新企业，已添加的照常用
             disabled  已停用：所有企业马上不能用（可恢复）
    ★ 名字全平台唯一：和任何企业自己登记的模型都不能重名（MarketNames）。
    """

    __tablename__ = "gw_market_model"

    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    caps: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    price: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    status: Mapped[MarketStatus] = mapped_column(String(16), default="listed", nullable=False)
    #: 下架原因：企业在模型详情里看得到
    delist_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    #: 开通时默认添加（模型平台的初始化项 default_models）
    default_adopt: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    #: 每个企业的默认上限：每分钟最多几次、同时最多几个请求；空 = 不限
    rpm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    concurrency: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # ── 上游（企业看不到）──
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoints: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict, nullable=False)
    upstream_model: Mapped[str] = mapped_column(String(200), nullable=False)
    #: 参数写法（gw_param_style.code）
    param_style: Mapped[str] = mapped_column(String(64), default="standard", nullable=False)
    #: 上游密钥的 KMS 密文（密钥 model.account）；自部署可以没有
    secret_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret_tail: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    egress: Mapped[str] = mapped_column(String(16), default="direct", nullable=False)
    first_content_timeout_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: 最近一次测试连接的时间和失败原因（成功为空）
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    check_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    @property
    def adoptable(self) -> bool:
        """能不能再给企业：上架中才能。"""
        return self.status == "listed"

    def mark(self, status: MarketStatus, reason: str = "") -> None:
        """上架、下架、停用。下架原因企业看得到，别的状态不留。"""
        self.status = status
        self.delist_reason = (reason.strip()[:200] or None) if status == "delisted" else None

    __table_args__ = (
        CheckConstraint("status IN ('listed','delisted','disabled')", name="status"),
        CheckConstraint("egress IN ('direct','proxy')", name="egress"),
    )


class GwMarketAdoption(TenantOwned, _Row, Base):
    """一个企业添加了一个市场模型：只是引用，不带上游。

    visibility  public 全员可选 / private 授权后可选
                （授权在用户中心：数据编码 Model，标识 = 模型名）
    enabled     本企业停用时为 false
    source      OPEN_DEFAULT 开通时 / TENANT 企业自己 / OPS_OFFER 运营提供 / MIGRATED 转来
    *_override  运营人员给这个企业单独调的上限；空 = 用市场模型的默认
    """

    __tablename__ = "gw_market_adoption"

    market_model_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, index=True)
    visibility: Mapped[Visibility] = mapped_column(String(16), default="public", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source: Mapped[AdoptionSource] = mapped_column(String(16), default="TENANT", nullable=False)
    rpm_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    concurrency_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    __table_args__ = (
        CheckConstraint("visibility IN ('public','private')", name="visibility"),
        CheckConstraint(
            "source IN ('OPEN_DEFAULT','TENANT','OPS_OFFER','MIGRATED')", name="source"
        ),
        UniqueConstraint(
            "tenant_uuid", "market_model_uuid", name="uq_gw_market_adoption_tenant_model"
        ),
    )


class GwParamStyle(_Row, Base):
    """参数写法（shared/params.py 的 ParamStyle）：平台级，不属于任何租户，平台运营在运营中心维护。

    templates  {格式: {通用参数: {取值或 "*": 要并进上游请求的 JSON 片段}}}
    base       在哪个写法的基础上改：某个格式的某个参数没写，就用 base 的
    builtin    产品自带的（迁移时建好）：能改不能删
    ★ 线路、市场模型按 code 引用；被引用的写法不能删。改完全平台的网关重新加载（全局配置版本号）。
    """

    __tablename__ = "gw_param_style"

    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    base: Mapped[str | None] = mapped_column(String(64), nullable=True)
    templates: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class GwAudit(TenantOwned, _Row, Base):
    __tablename__ = "gw_audit"

    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)

    __table_args__ = (Index("ix_gw_audit_target_at", "target", "created_at"),)


class GwModelCall(TenantOwned, Base):
    """调用记录：一次调用一条，只追加、不修改；按 started_at 按月分区（分区由 metering 建）。

    不存请求和回答的内容。主键带分区键（PostgreSQL 分区表的要求）。
    """

    __tablename__ = "gw_model_call"

    id: Mapped[int] = mapped_column(BigInteger, autoincrement=True, nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    call_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    key_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    key_kind: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    session_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    entry_format: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[CallStatus] = mapped_column(String(16), nullable=False)
    error_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    #: 每次尝试：route_uuid、account_uuid、上游模型、直通或转换、结果、耗时
    attempts: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    first_content_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    cache_hit_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    estimated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    #: 单价快照：input、cache_hit、output（元 / 百万 token）
    price: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=0, nullable=False)
    #: 转换时去掉的字段、参数整理的说明
    notes: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)

    __table_args__ = (
        PrimaryKeyConstraint("id", "started_at", name="pk_gw_model_call"),
        Index("uq_gw_model_call_uuid", "call_uuid", "started_at", unique=True),
        Index("ix_gw_model_call_tenant_time", "tenant_uuid", "started_at"),
        Index("ix_gw_model_call_key_time", "tenant_uuid", "key_uuid", "started_at"),
        Index("ix_gw_model_call_model_time", "tenant_uuid", "model", "started_at"),
        {"postgresql_partition_by": "RANGE (started_at)"},
    )
