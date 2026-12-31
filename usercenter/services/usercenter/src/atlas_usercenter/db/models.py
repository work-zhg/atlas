from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, cast
from uuid import UUID

from atlas_base import SOURCE_LOCALE, current_locale, utcnow, uuid7
from atlas_servicekit import JSONType, JSONTypeNullable, UTCDateTime, UUIDType
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

from ..errors import Conflict
from ..i18n import t
from ..states import CatalogSource, MenuType, Status, TenantStatus, UserType, check_in

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    @classmethod
    def table(cls) -> Table:
        return cast(Table, cls.__table__)


class Keys:
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, nullable=False, default=uuid7)


class Audited:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    created_by: Mapped[UUID | None] = mapped_column(UUIDType)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )
    updated_by: Mapped[UUID | None] = mapped_column(UUIDType)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class Tenant(Keys, Audited, Base):
    __tablename__ = "uc_tenant"

    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=TenantStatus.ACTIVE, nullable=False)
    admin_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    max_users: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    is_system: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )

    __table_args__ = (CheckConstraint(check_in("status", TenantStatus), name="status_enum"),)

    def usable(self) -> bool:
        return self.status == TenantStatus.ACTIVE and (
            self.expires_at is None or self.expires_at > utcnow()
        )

    def assert_not_system(self, what: str) -> None:
        if self.is_system:
            raise Conflict("SYSTEM_TENANT", t("tenant.systemCannot", what=what))


class TenantOwned:
    @declared_attr
    def tenant_uuid(cls) -> Mapped[UUID]:
        return mapped_column(ForeignKey("uc_tenant.uuid"), nullable=False)


class Translated:
    translations: Mapped[dict[str, dict[str, str]] | None] = mapped_column(JSONTypeNullable)

    def said(self, field: str) -> str:
        own = (self.translations or {}).get(current_locale()) or {}
        return own.get(field) or getattr(self, field) or ""

    def in_every_locale(self, *fields: str) -> dict[str, dict[str, str]]:
        source = {f: getattr(self, f) or "" for f in fields}
        return {SOURCE_LOCALE: source, **(self.translations or {})}


class Dept(Keys, Audited, TenantOwned, Base):
    __tablename__ = "uc_dept"

    parent_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    leader_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    path: Mapped[str] = mapped_column(String(400), nullable=False)
    depth: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    __table_args__ = (
        UniqueConstraint("parent_uuid", "name", name="uq_uc_dept_sibling_name"),
        CheckConstraint("position('/' in name) = 0", name="name_no_slash"),
        CheckConstraint("depth BETWEEN 1 AND 10", name="depth_range"),
        UniqueConstraint("tenant_uuid", "uuid", name="uq_uc_dept_tenant_uuid"),
        Index(
            "uq_uc_dept_single_root",
            "tenant_uuid",
            unique=True,
            postgresql_where=text("parent_uuid IS NULL"),
        ),
        ForeignKeyConstraint(
            ["tenant_uuid", "parent_uuid"],
            ["uc_dept.tenant_uuid", "uc_dept.uuid"],
            name="fk_uc_dept_parent",
        ),
        ForeignKeyConstraint(
            ["tenant_uuid", "leader_uuid"],
            ["uc_user.tenant_uuid", "uc_user.uuid"],
            name="fk_uc_dept_leader_uuid",
            use_alter=True,
        ),
        Index("ix_uc_dept_path", "path", postgresql_ops={"path": "varchar_pattern_ops"}),
        Index("ix_uc_dept_parent_sort", "parent_uuid", "sort"),
    )


class User(Keys, Audited, TenantOwned, Base):
    __tablename__ = "uc_user"

    account: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    email: Mapped[str | None] = mapped_column(String(128))
    phone: Mapped[str | None] = mapped_column(String(20))
    dept_uuid: Mapped[UUID | None] = mapped_column(UUIDType, index=True)
    status: Mapped[str] = mapped_column(String(16), default=Status.ACTIVE, nullable=False)
    user_type: Mapped[str] = mapped_column(
        String(8), default=UserType.HUMAN, server_default=UserType.HUMAN.value, nullable=False
    )
    owner_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    source_app_uuid: Mapped[UUID | None] = mapped_column(ForeignKey("uc_app.uuid"))
    external_ref: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(String(200))
    activated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    disabled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    disabled_by: Mapped[UUID | None] = mapped_column(UUIDType)
    disabled_reason: Mapped[str | None] = mapped_column(String(200))
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_login_ip: Mapped[str | None] = mapped_column(String(45))
    locale: Mapped[str | None] = mapped_column(String(16))
    timezone: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        CheckConstraint(check_in("status", Status), name="status_enum"),
        CheckConstraint(check_in("user_type", UserType), name="user_type_enum"),
        CheckConstraint("(user_type = 'digital') = (dept_uuid IS NULL)", name="digital_no_dept"),
        CheckConstraint(
            "(user_type = 'digital') = (owner_uuid IS NOT NULL AND source_app_uuid IS NOT NULL)",
            name="digital_owner_app",
        ),
        UniqueConstraint("tenant_uuid", "account", name="uq_uc_user_account"),
        UniqueConstraint("tenant_uuid", "email", name="uq_uc_user_email"),
        UniqueConstraint("tenant_uuid", "uuid", name="uq_uc_user_tenant_uuid"),
        ForeignKeyConstraint(
            ["tenant_uuid", "dept_uuid"],
            ["uc_dept.tenant_uuid", "uc_dept.uuid"],
            name="fk_uc_user_dept",
        ),
        ForeignKeyConstraint(
            ["tenant_uuid", "owner_uuid"],
            ["uc_user.tenant_uuid", "uc_user.uuid"],
            name="fk_uc_user_owner",
        ),
        Index(
            "uq_uc_user_digital_ref",
            "tenant_uuid",
            "source_app_uuid",
            "external_ref",
            unique=True,
            postgresql_where=text("user_type = 'digital'"),
        ),
        Index("ix_uc_user_type_status", "user_type", "status"),
    )

    @property
    def is_digital(self) -> bool:
        return self.user_type == UserType.DIGITAL


class GitAccount(Keys, TenantOwned, Base):
    __tablename__ = "uc_git_account"

    user_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_user.uuid", ondelete="CASCADE"), unique=True, nullable=False
    )
    status: Mapped[str | None] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    error: Mapped[str | None] = mapped_column(String(300))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (CheckConstraint(check_in("status", Status), name="status_enum"),)


class Credential(Keys, Base):
    __tablename__ = "uc_user_credential"

    user_uuid: Mapped[UUID] = mapped_column(ForeignKey("uc_user.uuid"), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    temp_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    password_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Session(Keys, Base):
    __tablename__ = "uc_session"

    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_user.uuid", ondelete="CASCADE"), nullable=False, index=True
    )
    ip: Mapped[str | None] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    prev_token_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    def reused(self, digest: str, now: datetime, grace: timedelta) -> bool:
        if self.token_hash == digest:
            return False
        return self.rotated_at is None or self.rotated_at + grace < now

    def rotate(self, digest: str, now: datetime) -> None:
        self.prev_token_hash = self.token_hash
        self.token_hash = digest
        self.rotated_at = now


class LoginLog(Keys, Base):
    __tablename__ = "uc_login_log"

    tenant_uuid: Mapped[UUID | None] = mapped_column(UUIDType, index=True)
    user_uuid: Mapped[UUID | None] = mapped_column(UUIDType, index=True)
    account: Mapped[str] = mapped_column(String(64), nullable=False)
    ip: Mapped[str | None] = mapped_column(String(45))
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(64))
    reason_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    app_name: Mapped[str | None] = mapped_column(String(50))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class App(Keys, Audited, Translated, Base):
    __tablename__ = "uc_app"

    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    code: Mapped[str | None] = mapped_column(String(32), unique=True)
    icon: Mapped[str | None] = mapped_column(String(16))
    description: Mapped[str | None] = mapped_column(String(200))
    app_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    secret_hash: Mapped[str | None] = mapped_column(String(64))
    secret_tail: Mapped[str | None] = mapped_column(String(4))
    secret_rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(16), default=Status.ACTIVE, nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    system_only: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    home_url: Mapped[str | None] = mapped_column(String(500))
    tenant_admin_role_uuid: Mapped[UUID | None] = mapped_column(
        ForeignKey(
            "uc_role.uuid",
            name="fk_uc_app_tenant_admin_role_uuid",
            ondelete="SET NULL",
            use_alter=True,
        )
    )
    webhook_url: Mapped[str | None] = mapped_column(String(500))
    webhook_secret_kms: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (CheckConstraint(check_in("status", Status), name="status_enum"),)


class TenantApp(Keys, TenantOwned, Base):
    __tablename__ = "uc_tenant_app"

    app_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_app.uuid", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), default=Status.ACTIVE, nullable=False)
    enabled_by: Mapped[UUID | None] = mapped_column(UUIDType)
    enabled_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint(check_in("status", Status), name="status_enum"),
        UniqueConstraint("tenant_uuid", "app_uuid", name="uq_uc_tenant_app"),
    )


class Operation(Keys, Translated, Base):
    __tablename__ = "uc_operation"

    app_uuid: Mapped[UUID] = mapped_column(ForeignKey("uc_app.uuid"), nullable=False)
    module: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source: Mapped[str] = mapped_column(String(16), default=CatalogSource.MANUAL, nullable=False)

    __table_args__ = (UniqueConstraint("app_uuid", "code", name="uq_uc_operation_code"),)


class Menu(Keys, Translated, Base):
    __tablename__ = "uc_menu"

    app_uuid: Mapped[UUID] = mapped_column(ForeignKey("uc_app.uuid"), nullable=False)
    parent_uuid: Mapped[UUID | None] = mapped_column(ForeignKey("uc_menu.uuid"))
    type: Mapped[str] = mapped_column(String(8), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    icon: Mapped[str | None] = mapped_column(String(16))
    path: Mapped[str | None] = mapped_column(String(200))
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source: Mapped[str] = mapped_column(String(16), default=CatalogSource.MANUAL, nullable=False)

    __table_args__ = (
        UniqueConstraint("app_uuid", "code", name="uq_uc_menu_code"),
        CheckConstraint(check_in("type", MenuType), name="type_enum"),
        CheckConstraint("(type = 'menu') = (path IS NOT NULL)", name="path_iff_menu"),
        CheckConstraint("type = 'menu' OR NOT is_public", name="public_only_menu"),
        Index(
            "uq_uc_menu_path",
            "app_uuid",
            "path",
            unique=True,
            postgresql_where=text("path IS NOT NULL"),
        ),
    )


class Role(Keys, Audited, Translated, Base):
    __tablename__ = "uc_role"

    app_uuid: Mapped[UUID] = mapped_column(ForeignKey("uc_app.uuid"), nullable=False)
    tenant_uuid: Mapped[UUID | None] = mapped_column(ForeignKey("uc_tenant.uuid"))
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str | None] = mapped_column(String(200))
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    system_only: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )

    @property
    def shared(self) -> bool:
        return self.tenant_uuid is None

    def said(self, field: str) -> str:
        return super().said(field) if self.shared else getattr(self, field) or ""

    __table_args__ = (
        Index(
            "uq_uc_role_code",
            text("coalesce(tenant_uuid, '00000000-0000-0000-0000-000000000000'::uuid)"),
            "code",
            unique=True,
        ),
        Index(
            "uq_uc_role_name",
            text("coalesce(tenant_uuid, '00000000-0000-0000-0000-000000000000'::uuid)"),
            "app_uuid",
            "name",
            unique=True,
        ),
    )


class RoleOperation(Keys, Base):
    __tablename__ = "uc_role_operation"

    role_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_role.uuid", ondelete="CASCADE"), nullable=False
    )
    operation_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_operation.uuid", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (UniqueConstraint("role_uuid", "operation_uuid", name="uq_uc_role_op"),)


class RoleMenu(Keys, Base):
    __tablename__ = "uc_role_menu"

    role_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_role.uuid", ondelete="CASCADE"), nullable=False
    )
    menu_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_menu.uuid", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (UniqueConstraint("role_uuid", "menu_uuid", name="uq_uc_role_menu"),)


class DataType(Keys, Translated, Base):
    __tablename__ = "uc_data_type"

    app_uuid: Mapped[UUID] = mapped_column(ForeignKey("uc_app.uuid"), nullable=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str | None] = mapped_column(String(200))


class DataTypeReader(Keys, Base):
    __tablename__ = "uc_data_type_reader"

    data_type_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_data_type.uuid", ondelete="CASCADE"), nullable=False
    )
    app_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_app.uuid", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("data_type_uuid", "app_uuid", name="uq_uc_data_type_reader"),
    )


class Position(Keys, Audited, TenantOwned, Base):
    __tablename__ = "uc_position"

    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "code", name="uq_uc_position_code"),
        UniqueConstraint("tenant_uuid", "name", name="uq_uc_position_name"),
        UniqueConstraint("tenant_uuid", "uuid", name="uq_uc_position_tenant_uuid"),
    )


class PositionRole(Keys, TenantOwned, Base):
    __tablename__ = "uc_position_role"

    position_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    role_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_role.uuid", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("position_uuid", "role_uuid", name="uq_uc_position_role"),
        ForeignKeyConstraint(
            ["tenant_uuid", "position_uuid"],
            ["uc_position.tenant_uuid", "uc_position.uuid"],
            name="fk_uc_position_role_position",
            ondelete="CASCADE",
        ),
    )


class Grant(Keys, TenantOwned, Base):
    __tablename__ = "uc_grant"

    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    position_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    role_uuid: Mapped[UUID | None] = mapped_column(ForeignKey("uc_role.uuid", ondelete="CASCADE"))
    subject_type: Mapped[str] = mapped_column(String(8), nullable=False)
    user_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    dept_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    include_sub: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    granted_by: Mapped[UUID | None] = mapped_column(UUIDType)
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "((kind = 'position') = (position_uuid IS NOT NULL))"
            " AND ((kind = 'role') = (role_uuid IS NOT NULL))",
            name="kind_target",
        ),
        CheckConstraint(
            "((subject_type = 'user') = (user_uuid IS NOT NULL))"
            " AND ((subject_type = 'dept') = (dept_uuid IS NOT NULL))",
            name="subject",
        ),
        CheckConstraint("subject_type = 'dept' OR NOT include_sub", name="sub_only_dept"),
        Index(
            "uq_uc_grant",
            "kind",
            text("coalesce(position_uuid, role_uuid)"),
            text("coalesce(user_uuid, dept_uuid)"),
            unique=True,
        ),
        Index("ix_uc_grant_user", "user_uuid", postgresql_where=text("user_uuid IS NOT NULL")),
        Index("ix_uc_grant_dept", "dept_uuid", postgresql_where=text("dept_uuid IS NOT NULL")),
        Index("ix_uc_grant_role", "role_uuid", postgresql_where=text("role_uuid IS NOT NULL")),
        Index(
            "ix_uc_grant_pos", "position_uuid", postgresql_where=text("position_uuid IS NOT NULL")
        ),
        ForeignKeyConstraint(
            ["tenant_uuid", "position_uuid"],
            ["uc_position.tenant_uuid", "uc_position.uuid"],
            name="fk_uc_grant_position",
        ),
        ForeignKeyConstraint(
            ["tenant_uuid", "user_uuid"],
            ["uc_user.tenant_uuid", "uc_user.uuid"],
            name="fk_uc_grant_user",
        ),
        ForeignKeyConstraint(
            ["tenant_uuid", "dept_uuid"],
            ["uc_dept.tenant_uuid", "uc_dept.uuid"],
            name="fk_uc_grant_dept",
            ondelete="CASCADE",
        ),
    )


class DataObject(Keys, TenantOwned, Base):
    __tablename__ = "uc_data_object"

    data_type_uuid: Mapped[UUID] = mapped_column(ForeignKey("uc_data_type.uuid"), nullable=False)
    data_id: Mapped[str] = mapped_column(String(64), nullable=False)
    data_name: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "data_type_uuid", "data_id", name="uq_uc_data_object"),
        UniqueConstraint("tenant_uuid", "uuid", name="uq_uc_data_object_tenant_uuid"),
    )


class DataAcl(Keys, TenantOwned, Base):
    __tablename__ = "uc_data_acl"

    data_object_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    subject_type: Mapped[str] = mapped_column(String(8), nullable=False)
    user_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    dept_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    include_sub: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    granted_by: Mapped[UUID | None] = mapped_column(UUIDType)
    granted_app_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint("level IN (1, 2, 3)", name="level_enum"),
        CheckConstraint(
            "((subject_type = 'user') = (user_uuid IS NOT NULL))"
            " AND ((subject_type = 'dept') = (dept_uuid IS NOT NULL))",
            name="subject",
        ),
        CheckConstraint("subject_type = 'dept' OR NOT include_sub", name="sub_only_dept"),
        Index(
            "uq_uc_data_acl",
            "data_object_uuid",
            text("coalesce(user_uuid, dept_uuid)"),
            unique=True,
        ),
        Index("ix_uc_data_acl_user", "user_uuid", postgresql_where=text("user_uuid IS NOT NULL")),
        Index("ix_uc_data_acl_dept", "dept_uuid", postgresql_where=text("dept_uuid IS NOT NULL")),
        ForeignKeyConstraint(
            ["tenant_uuid", "data_object_uuid"],
            ["uc_data_object.tenant_uuid", "uc_data_object.uuid"],
            name="fk_uc_data_acl_object",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_uuid", "user_uuid"],
            ["uc_user.tenant_uuid", "uc_user.uuid"],
            name="fk_uc_data_acl_user",
        ),
        ForeignKeyConstraint(
            ["tenant_uuid", "dept_uuid"],
            ["uc_dept.tenant_uuid", "uc_dept.uuid"],
            name="fk_uc_data_acl_dept",
            ondelete="CASCADE",
        ),
    )


class DataTypeAcl(Keys, TenantOwned, Base):
    __tablename__ = "uc_data_type_acl"

    data_type_uuid: Mapped[UUID] = mapped_column(
        ForeignKey("uc_data_type.uuid", ondelete="CASCADE"), nullable=False
    )
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    subject_type: Mapped[str] = mapped_column(String(8), nullable=False)
    user_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    dept_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    include_sub: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    granted_by: Mapped[UUID | None] = mapped_column(UUIDType)
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_uuid", "user_uuid"],
            ["uc_user.tenant_uuid", "uc_user.uuid"],
            name="fk_uc_data_type_acl_user",
        ),
        ForeignKeyConstraint(
            ["tenant_uuid", "dept_uuid"],
            ["uc_dept.tenant_uuid", "uc_dept.uuid"],
            name="fk_uc_data_type_acl_dept",
            ondelete="CASCADE",
        ),
        CheckConstraint("level IN (1, 2, 3)", name="level_enum"),
        CheckConstraint(
            "((subject_type = 'user') = (user_uuid IS NOT NULL))"
            " AND ((subject_type = 'dept') = (dept_uuid IS NOT NULL))",
            name="subject",
        ),
        CheckConstraint("subject_type = 'dept' OR NOT include_sub", name="sub_only_dept"),
        Index(
            "uq_uc_data_type_acl",
            "tenant_uuid",
            "data_type_uuid",
            text("coalesce(user_uuid, dept_uuid)"),
            unique=True,
        ),
        Index(
            "ix_uc_data_type_acl_user", "user_uuid", postgresql_where=text("user_uuid IS NOT NULL")
        ),
        Index(
            "ix_uc_data_type_acl_dept", "dept_uuid", postgresql_where=text("dept_uuid IS NOT NULL")
        ),
    )


class AuditEvent(Keys, Base):
    __tablename__ = "uc_audit_event"

    tenant_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    actor_type: Mapped[str] = mapped_column(String(8), nullable=False)
    actor_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_uuid: Mapped[UUID | None] = mapped_column(UUIDType)
    target_name: Mapped[str | None] = mapped_column(String(200))
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONType)

    __table_args__ = (
        Index("ix_uc_audit_event_time", text("occurred_at DESC")),
        Index("ix_uc_audit_event_tenant", "tenant_uuid", text("occurred_at DESC")),
        Index("ix_uc_audit_event_target", "target_type", "target_uuid"),
    )
