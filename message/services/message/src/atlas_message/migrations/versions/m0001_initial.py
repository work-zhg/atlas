"""消息服务的初始表

Revision ID: m0001
Revises:
Create Date: 2026-12-25

    msg_bot                  机器人（凭据只存 KMS 密文）
    msg_account              渠道里的账号，验证过才对应到员工
    msg_chat / msg_inbound   会话、收到的消息
    msg_delivery             要送给接入系统的
    msg_outbound / msg_send  系统交来要发的、拆成的几段
    msg_recipient            按人发的通知发给谁，每人一行
    msg_match                按手机号找到的渠道账号，只用来发通知

不建外键，引用由代码维护；每张表带 tenant_uuid（按企业自动过滤）。
设计见 c4-model/message/design-message.html。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "m0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def _table(
    name: str, uuid_col: str, *cols: sa.Column, checks: dict[str, str] | None = None
) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(uuid_col, sa.Uuid(), nullable=False),
        *cols,
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{name}"),
        sa.UniqueConstraint(uuid_col, name=f"uq_{name}_{uuid_col}"),
        *(
            sa.CheckConstraint(rule, name=op.f(f"ck_{name}_{what}"))
            for what, rule in (checks or {}).items()
        ),
    )
    op.create_index(f"ix_{name}_tenant_uuid", name, ["tenant_uuid"])


def _queued() -> list[sa.Column]:
    return [
        sa.Column("order_key", sa.String(300), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_try_at", _TS, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
    ]


def upgrade() -> None:
    _table(
        "msg_bot",
        "bot_uuid",
        sa.Column("owner_system", sa.String(64), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("credential_kms", sa.Text(), nullable=False),
        sa.Column("last_in_at", _TS, nullable=True),
        sa.Column("created_by", sa.Text(), nullable=False),
        checks={"status_enum": "status IN ('ready','invalid','disabled')"},
    )
    op.create_index("uk_msg_bot_external", "msg_bot", ["channel", "external_id"], unique=True)
    op.create_index("ix_msg_bot_owner", "msg_bot", ["tenant_uuid", "owner_system"])

    _table(
        "msg_account",
        "account_uuid",
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("org_id", sa.String(200), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("uid", sa.String(64), nullable=True),
        sa.Column("verified_at", _TS, nullable=True),
    )
    op.create_index(
        "uk_msg_account_external",
        "msg_account",
        ["tenant_uuid", "channel", "org_id", "external_id"],
        unique=True,
    )
    op.create_index(
        "uk_msg_account_uid", "msg_account", ["tenant_uuid", "channel", "uid"], unique=True
    )

    _table(
        "msg_chat",
        "chat_uuid",
        sa.Column("bot_uuid", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("peer_id", sa.String(200), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("last_in_at", _TS, nullable=True),
        checks={"kind_enum": "kind IN ('single','group')"},
    )
    op.create_index("uk_msg_chat", "msg_chat", ["bot_uuid", "external_id"], unique=True)

    _table(
        "msg_inbound",
        "inbound_uuid",
        *_queued(),
        sa.Column("bot_uuid", sa.Uuid(), nullable=False),
        sa.Column("chat_uuid", sa.Uuid(), nullable=True),
        sa.Column("account_uuid", sa.Uuid(), nullable=True),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("conversation", sa.String(200), nullable=False),
        sa.Column("raw", JSONB(none_as_null=True), nullable=True),
        sa.Column("sent_at", _TS, nullable=False),
        checks={"status_enum": "status IN ('received','unverified','handed','ignored','expired')"},
    )
    op.create_index("uk_msg_inbound", "msg_inbound", ["bot_uuid", "external_id"], unique=True)
    op.create_index("ix_msg_inbound_due", "msg_inbound", ["status", "next_try_at"])
    op.create_index("ix_msg_inbound_order", "msg_inbound", ["order_key", "id"])
    op.create_index("ix_msg_inbound_account", "msg_inbound", ["account_uuid", "status"])

    _table(
        "msg_delivery",
        "delivery_uuid",
        *_queued(),
        sa.Column("system", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("chat_uuid", sa.Uuid(), nullable=True),
        sa.Column("uid", sa.String(64), nullable=True),
        sa.Column("body", JSONB(none_as_null=True), nullable=True),
        sa.Column("delivered_at", _TS, nullable=True),
        sa.Column("told_at", _TS, nullable=True),
        checks={
            "status_enum": "status IN ('waiting','delivered','failed')",
            "kind_enum": "kind IN ('message','bot_state')",
        },
    )
    op.create_index("ix_msg_delivery_due", "msg_delivery", ["status", "next_try_at"])
    op.create_index("ix_msg_delivery_order", "msg_delivery", ["order_key", "id"])

    _table(
        "msg_outbound",
        "message_uuid",
        sa.Column("system", sa.String(64), nullable=False),
        sa.Column("client_id", sa.String(200), nullable=True),
        sa.Column("bot_uuid", sa.Uuid(), nullable=False),
        sa.Column("chat_uuid", sa.Uuid(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
    )
    op.create_index(
        "uk_msg_outbound_client",
        "msg_outbound",
        ["tenant_uuid", "system", "client_id"],
        unique=True,
    )

    _table(
        "msg_send",
        "send_uuid",
        *_queued(),
        sa.Column("message_uuid", sa.Uuid(), nullable=False),
        sa.Column("bot_uuid", sa.Uuid(), nullable=False),
        sa.Column("chat_uuid", sa.Uuid(), nullable=True),
        sa.Column("batch", sa.Integer(), nullable=True),
        sa.Column("part", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("external_id", sa.String(200), nullable=True),
        sa.Column("sent_at", _TS, nullable=True),
        checks={"status_enum": "status IN ('queued','sending','sent','failed','unknown')"},
    )
    op.create_index("ix_msg_send_due", "msg_send", ["status", "next_try_at"])
    op.create_index("ix_msg_send_order", "msg_send", ["order_key", "id"])
    op.create_index("ix_msg_send_message", "msg_send", ["message_uuid"])

    _table(
        "msg_recipient",
        "recipient_uuid",
        sa.Column("message_uuid", sa.Uuid(), nullable=False),
        sa.Column("uid", sa.String(64), nullable=False),
        sa.Column("batch", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index("uk_msg_recipient", "msg_recipient", ["message_uuid", "uid"], unique=True)

    _table(
        "msg_match",
        "match_uuid",
        sa.Column("bot_uuid", sa.Uuid(), nullable=False),
        sa.Column("uid", sa.String(64), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=False),
    )
    op.create_index("uk_msg_match", "msg_match", ["bot_uuid", "uid"], unique=True)


def downgrade() -> None:
    for name in (
        "msg_match",
        "msg_recipient",
        "msg_send",
        "msg_outbound",
        "msg_delivery",
        "msg_inbound",
        "msg_chat",
        "msg_account",
        "msg_bot",
    ):
        op.drop_table(name)
