"""自助注册企业（c4-model/opscenter/code-signup.html、design-tenant-signup.html）

Revision ID: o0004_tenant_signup
Revises: o0003_uc_identity
Create Date: 2026-12-08

· ops_tenant_operation 加 initiator（OPERATOR | SIGNUP），状态多一个 VOID（自助注册的第一步确认
  用户中心没建成，整次作废）。升级前的操作都是运营人员发起的。
· 新表：ops_signup_settings（全平台一行，建好时入口是关的）、ops_signup_record、ops_signup_counter。

★ check 约束只写短名（status_enum）：命名约定会补成 ck_ops_tenant_operation_status_enum。
  o0001 建的被套了两层（见 o0002），删的时候两种名字都试。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "o0004_tenant_signup"
down_revision: str | Sequence[str] | None = "o0003_uc_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "ops_tenant_operation"
_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_TS = sa.DateTime(timezone=True)

#: 默认的注册方案和上限（和 atlas_opscenter.signup 里的默认值一致）
_PLAN = {
    "apps": ["atlas"],
    "apps_for_everyone": True,
    "max_users": 5,
    "valid_days": 30,
    "quotas": {},
    "install_default_skills": True,
}
_LIMITS = {"checks_per_ip_minute": 20, "submits_per_ip_hour": 3, "signups_per_day": 50}


def _id(table: str) -> list[sa.SchemaItem]:
    return [
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def _drop_status_check() -> None:
    for name in (f"ck_{_TABLE}_ck_{_TABLE}_status_enum", f"ck_{_TABLE}_status_enum"):
        op.execute(f'ALTER TABLE {_TABLE} DROP CONSTRAINT IF EXISTS "{name}"')


def upgrade() -> None:
    op.add_column(
        _TABLE, sa.Column("initiator", sa.String(16), nullable=False, server_default="OPERATOR")
    )
    _drop_status_check()
    op.create_check_constraint("status_enum", _TABLE, "status IN ('RUNNING','DONE','VOID')")
    op.create_check_constraint("initiator_enum", _TABLE, "initiator IN ('OPERATOR','SIGNUP')")

    settings = op.create_table(
        "ops_signup_settings",
        *_id("ops_signup_settings"),
        sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("plan", _JSON, nullable=False),
        sa.Column("limits", _JSON, nullable=False),
        sa.Column("reserved_codes", _JSON, nullable=False),
        sa.Column("terms_url", sa.String(512), nullable=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("updated_by", sa.Uuid, nullable=True),
        sa.Column("updated_by_name", sa.String(32), nullable=True),
        sa.Column("updated_at", _TS, nullable=False),
    )
    op.execute(
        settings.insert().values(
            enabled=False,
            plan=_PLAN,
            limits=_LIMITS,
            reserved_codes=[],
            terms_url=None,
            version=1,
            updated_at=sa.func.now(),
        )
    )

    op.create_table(
        "ops_signup_record",
        *_id("ops_signup_record"),
        sa.Column("signup_uuid", sa.Uuid, nullable=False),
        sa.Column("tenant_uuid", sa.Uuid, nullable=False),
        sa.Column("tenant_code", sa.String(32), nullable=False),
        sa.Column("tenant_name", sa.String(64), nullable=False),
        sa.Column("admin_account", sa.String(32), nullable=False),
        sa.Column("operation_uuid", sa.Uuid, nullable=False),
        sa.Column("ip", sa.String(45), nullable=False),
        sa.Column("receipt_hash", sa.String(64), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.UniqueConstraint("signup_uuid", name="uq_ops_signup_record_signup_uuid"),
        sa.UniqueConstraint("receipt_hash", name="uq_ops_signup_record_receipt_hash"),
    )
    op.create_index("ix_ops_signup_record_created", "ops_signup_record", ["created_at"])
    op.create_index("ix_ops_signup_record_ip", "ops_signup_record", ["ip", "created_at"])

    op.create_table(
        "ops_signup_counter",
        *_id("ops_signup_counter"),
        sa.Column("ip", sa.String(45), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("window_start", _TS, nullable=False),
        sa.Column("hits", sa.Integer, nullable=False),
        sa.UniqueConstraint("ip", "kind", "window_start", name="uk_ops_signup_counter_window"),
    )


def downgrade() -> None:
    op.drop_table("ops_signup_counter")
    op.drop_table("ops_signup_record")
    op.drop_table("ops_signup_settings")
    op.execute(
        "DELETE FROM ops_operation_step WHERE operation_uuid IN "
        f"(SELECT operation_uuid FROM {_TABLE} WHERE status = 'VOID')"
    )
    op.execute(f"DELETE FROM {_TABLE} WHERE status = 'VOID'")
    op.drop_constraint("initiator_enum", _TABLE, type_="check")
    _drop_status_check()
    op.create_check_constraint("status_enum", _TABLE, "status IN ('RUNNING','DONE')")
    op.drop_column(_TABLE, "initiator")
