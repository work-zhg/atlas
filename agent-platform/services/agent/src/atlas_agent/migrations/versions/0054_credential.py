"""凭据第二版：统一凭据表；SSH 密钥搬进来；取消出站凭据档案

Revision ID: 0054_credential
Revises: 0053_credential_repo_key
Create Date: 2026-12-05

c4-model/agent/credentials/design-credentials.html。五种凭据、三级主体共用 credential（占槽
credential_slot、主体设置 credential_owner_setting、操作事件 credential_event），网站领域的
主机信任 credential_host_trust，下发领域的使用记录 credential_usage。

存量搬迁：
    ssh_key            → credential（kind=ssh，credential_uuid 沿用 key_uuid：代码仓库的登记
                         credential_repo_key 不用改）+ credential_slot（ssh:主机:端口）；网站写成
                         「其他地址」h:主机[:端口]；私钥密文原样搬（atlas.ssh-key 的密文，维护任务
                         每天换成 atlas.credential 的）
    ssh_key.host_keys  → credential_host_trust（同一租户同一主机取第一行）
    ssh_key_event      → credential_event；ssh_key_delivery → credential_usage
然后删掉这三张旧表和 thread.credential_profiles（凭据只看以谁的身份运行，不按会话选）。

★ 降级只恢复表结构：旧表、旧列建回来是空的，新表里的凭据丢弃。
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL, TS_COL, UUID_COL, now_default, text_default

revision: str = "0054_credential"
down_revision: str | Sequence[str] | None = "0053_credential_repo_key"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS_COL, nullable=False, server_default=now_default()),
        sa.Column("updated_at", TS_COL, nullable=False, server_default=now_default()),
    ]


def _create_tables() -> None:
    op.create_table(
        "credential",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("credential_uuid", UUID_COL, nullable=False),
        sa.Column("owner_kind", sa.String(16), nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("agent_uuid", UUID_COL, nullable=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("sites", JSON_COL, nullable=False),
        sa.Column("public", JSON_COL, nullable=False),
        sa.Column("sealed", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_by_uuid", UUID_COL, nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_credential"),
        sa.UniqueConstraint("credential_uuid", name="uk_credential_uuid"),
        sa.CheckConstraint(
            "owner_kind IN ('tenant','user','agent')", name=op.f("ck_credential_owner_kind_enum")
        ),
        sa.CheckConstraint(
            "kind IN ('ssh','token','password','env','file')", name=op.f("ck_credential_kind_enum")
        ),
    )
    op.create_index("ix_credential_tenant_uuid", "credential", ["tenant_uuid"])
    op.create_index("ix_credential_owner", "credential", ["owner_kind", "owner_uuid"])

    op.create_table(
        "credential_slot",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("credential_uuid", UUID_COL, nullable=False),
        sa.Column("owner_kind", sa.String(16), nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("slot", sa.String(320), nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_credential_slot"),
        sa.UniqueConstraint("owner_kind", "owner_uuid", "slot", name="uk_credential_slot"),
    )
    op.create_index("ix_credential_slot_tenant_uuid", "credential_slot", ["tenant_uuid"])
    op.create_index("ix_credential_slot_credential", "credential_slot", ["credential_uuid"])

    op.create_table(
        "credential_owner_setting",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("owner_kind", sa.String(16), nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("use_shared", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_credential_owner_setting"),
        sa.UniqueConstraint("owner_kind", "owner_uuid", name="uk_credential_owner_setting"),
    )
    op.create_index(
        "ix_credential_owner_setting_tenant_uuid", "credential_owner_setting", ["tenant_uuid"]
    )

    op.create_table(
        "credential_event",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("event_uuid", UUID_COL, nullable=False),
        sa.Column("credential_uuid", UUID_COL, nullable=False),
        sa.Column("owner_kind", sa.String(16), nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("summary", sa.String(256), nullable=False),
        sa.Column("actor_uuid", UUID_COL, nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_credential_event"),
        sa.UniqueConstraint("event_uuid", name="uk_credential_event_uuid"),
    )
    op.create_index("ix_credential_event_tenant_uuid", "credential_event", ["tenant_uuid"])
    op.create_index(
        "ix_credential_event_owner", "credential_event", ["owner_kind", "owner_uuid", "created_at"]
    )

    op.create_table(
        "credential_host_trust",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("host", sa.String(253), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False, server_default=sa.text("22")),
        sa.Column("keys", sa.Text(), nullable=False),
        sa.Column("fingerprints", JSON_COL, nullable=False),
        sa.Column("state", sa.String(16), nullable=False, server_default="trusted"),
        sa.Column("pending_keys", sa.Text(), nullable=True),
        sa.Column("checked_at", TS_COL, nullable=False),
        sa.Column("accepted_by_uuid", UUID_COL, nullable=True),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_credential_host_trust"),
        sa.UniqueConstraint("tenant_uuid", "host", "port", name="uk_credential_host_trust"),
        sa.CheckConstraint(
            "state IN ('trusted','changed')", name=op.f("ck_credential_host_trust_state_enum")
        ),
    )
    op.create_index(
        "ix_credential_host_trust_tenant_uuid", "credential_host_trust", ["tenant_uuid"]
    )

    op.create_table(
        "credential_usage",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("credential_uuid", UUID_COL, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("root_thread_uuid", UUID_COL, nullable=False),
        sa.Column("first_at", TS_COL, nullable=False),
        sa.Column("last_at", TS_COL, nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_credential_usage"),
        sa.UniqueConstraint(
            "credential_uuid", "version", "root_thread_uuid", name="uk_credential_usage"
        ),
    )
    op.create_index("ix_credential_usage_tenant_uuid", "credential_usage", ["tenant_uuid"])
    op.create_index("ix_credential_usage_last", "credential_usage", ["credential_uuid", "last_at"])


# ---------------------------------------------------------------------- 存量搬迁

ssh_key = sa.table(
    "ssh_key",
    *(
        sa.column(c)
        for c in (
            "tenant_uuid",
            "key_uuid",
            "owner_uuid",
            "owner_kind",
            "agent_uuid",
            "name",
            "host",
            "port",
            "public_key",
            "fingerprint",
            "sealed_private",
            "host_keys",
            "enabled",
            "version",
            "created_by_uuid",
            "created_at",
            "updated_at",
        )
    ),
)
ssh_key_event = sa.table(
    "ssh_key_event",
    *(
        sa.column(c)
        for c in (
            "tenant_uuid",
            "event_uuid",
            "key_uuid",
            "owner_uuid",
            "kind",
            "fingerprint",
            "key_name",
            "endpoint",
            "actor_uuid",
            "created_at",
        )
    ),
)
ssh_key_delivery = sa.table(
    "ssh_key_delivery",
    *(
        sa.column(c)
        for c in ("tenant_uuid", "key_uuid", "key_version", "thread_uuid", "first_at", "last_at")
    ),
)
_OWNER = {"person": "user", "digital_employee": "agent"}
_EVENT = {"rekeyed": "rotated", "host_trusted": "updated"}


def _fingerprint(blob: str) -> str:
    digest = hashlib.sha256(base64.b64decode(blob)).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


def _endpoint(host: str, port: int) -> str:
    return host if port == 22 else f"{host}:{port}"


def _move_rows() -> None:
    bind = op.get_bind()
    credential = sa.table(
        "credential",
        *(
            sa.column(c, JSON_COL) if c in ("sites", "public") else sa.column(c)
            for c in _CREDENTIAL_COLS
        ),
    )
    slot = sa.table(
        "credential_slot",
        *(
            sa.column(c)
            for c in ("tenant_uuid", "credential_uuid", "owner_kind", "owner_uuid", "slot")
        ),
    )
    trust = sa.table(
        "credential_host_trust",
        *(
            sa.column(c, JSON_COL) if c == "fingerprints" else sa.column(c)
            for c in ("tenant_uuid", "host", "port", "keys", "fingerprints", "state", "checked_at")
        ),
    )
    now = datetime.now(UTC)
    seen_hosts: set[tuple[Any, str, int]] = set()
    owners: dict[Any, tuple[str, Any]] = {}
    for r in bind.execute(sa.select(ssh_key)).mappings():
        kind = _OWNER.get(r["owner_kind"], "user")
        owners[r["key_uuid"]] = (kind, r["owner_uuid"])
        public_key = str(r["public_key"])
        bind.execute(
            sa.insert(credential).values(
                tenant_uuid=r["tenant_uuid"],
                credential_uuid=r["key_uuid"],
                owner_kind=kind,
                owner_uuid=r["owner_uuid"],
                agent_uuid=r["agent_uuid"],
                kind="ssh",
                name=r["name"],
                sites=[f"h:{_endpoint(r['host'], r['port'])}"],
                public={
                    "key_type": public_key.split()[0].removeprefix("ssh-").upper(),
                    "fingerprint": r["fingerprint"],
                    "public_key": public_key,
                    "source": "generate",
                },
                sealed=r["sealed_private"],
                enabled=r["enabled"],
                version=r["version"],
                created_by_uuid=r["created_by_uuid"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
        )
        bind.execute(
            sa.insert(slot).values(
                tenant_uuid=r["tenant_uuid"],
                credential_uuid=r["key_uuid"],
                owner_kind=kind,
                owner_uuid=r["owner_uuid"],
                slot=f"ssh:{r['host']}:{r['port']}",
            )
        )
        key = (r["tenant_uuid"], r["host"], r["port"])
        lines = [x for x in str(r["host_keys"] or "").splitlines() if x.strip()]
        if key in seen_hosts or not lines:
            continue
        seen_hosts.add(key)
        bind.execute(
            sa.insert(trust).values(
                tenant_uuid=r["tenant_uuid"],
                host=r["host"],
                port=r["port"],
                keys="\n".join(lines),
                fingerprints=[_fingerprint(x.split()[2]) for x in lines],
                state="trusted",
                checked_at=now,
            )
        )

    event = sa.table(
        "credential_event",
        *(
            sa.column(c)
            for c in (
                "tenant_uuid",
                "event_uuid",
                "credential_uuid",
                "owner_kind",
                "owner_uuid",
                "kind",
                "summary",
                "actor_uuid",
                "created_at",
                "updated_at",
            )
        ),
    )
    for r in bind.execute(sa.select(ssh_key_event)).mappings():
        owner_kind = owners.get(r["key_uuid"], ("user", r["owner_uuid"]))[0]
        bind.execute(
            sa.insert(event).values(
                tenant_uuid=r["tenant_uuid"],
                event_uuid=r["event_uuid"],
                credential_uuid=r["key_uuid"],
                owner_kind=owner_kind,
                owner_uuid=r["owner_uuid"],
                kind=_EVENT.get(r["kind"], r["kind"]),
                summary=f"{r['key_name']} · SSH 密钥 · {r['endpoint']} · {r['fingerprint']}"[:256],
                actor_uuid=r["actor_uuid"],
                created_at=r["created_at"],
                updated_at=r["created_at"],
            )
        )

    usage = sa.table(
        "credential_usage",
        *(
            sa.column(c)
            for c in (
                "tenant_uuid",
                "credential_uuid",
                "version",
                "root_thread_uuid",
                "first_at",
                "last_at",
            )
        ),
    )
    for r in bind.execute(sa.select(ssh_key_delivery)).mappings():
        bind.execute(
            sa.insert(usage).values(
                tenant_uuid=r["tenant_uuid"],
                credential_uuid=r["key_uuid"],
                version=r["key_version"],
                root_thread_uuid=r["thread_uuid"],
                first_at=r["first_at"],
                last_at=r["last_at"],
            )
        )


_CREDENTIAL_COLS = (
    "tenant_uuid",
    "credential_uuid",
    "owner_kind",
    "owner_uuid",
    "agent_uuid",
    "kind",
    "name",
    "sites",
    "public",
    "sealed",
    "enabled",
    "version",
    "created_by_uuid",
    "created_at",
    "updated_at",
)


def upgrade() -> None:
    _create_tables()
    _move_rows()
    op.drop_table("ssh_key_delivery")
    op.drop_table("ssh_key_event")
    op.drop_table("ssh_key")
    op.drop_column("thread", "credential_profiles")


def downgrade() -> None:
    op.add_column(
        "thread",
        sa.Column(
            "credential_profiles", JSON_COL, nullable=False, server_default=text_default("[]")
        ),
    )
    op.create_table(
        "ssh_key",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("key_uuid", UUID_COL, nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("owner_kind", sa.String(16), nullable=False),
        sa.Column("agent_uuid", UUID_COL, nullable=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("host", sa.String(253), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False, server_default=sa.text("22")),
        sa.Column("public_key", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("sealed_private", sa.Text(), nullable=False),
        sa.Column("host_keys", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_by_uuid", UUID_COL, nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_ssh_key"),
        sa.UniqueConstraint("key_uuid", name="uk_ssh_key_uuid"),
        sa.UniqueConstraint("owner_uuid", "host", "port", name="uk_ssh_key_owner_host"),
        sa.CheckConstraint(
            "owner_kind IN ('person','digital_employee')",
            name=op.f("ck_ssh_key_owner_kind_enum"),
        ),
    )
    op.create_index("ix_ssh_key_tenant_uuid", "ssh_key", ["tenant_uuid"])
    op.create_table(
        "ssh_key_event",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("event_uuid", UUID_COL, nullable=False),
        sa.Column("key_uuid", UUID_COL, nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("key_name", sa.String(64), nullable=False),
        sa.Column("endpoint", sa.String(260), nullable=False),
        sa.Column("actor_uuid", UUID_COL, nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_ssh_key_event"),
        sa.UniqueConstraint("event_uuid", name="uk_ssh_key_event_uuid"),
    )
    op.create_index("ix_ssh_key_event_tenant_uuid", "ssh_key_event", ["tenant_uuid"])
    op.create_index("ix_ssh_key_event_owner", "ssh_key_event", ["owner_uuid", "created_at"])
    op.create_table(
        "ssh_key_delivery",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("delivery_uuid", UUID_COL, nullable=False),
        sa.Column("key_uuid", UUID_COL, nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("first_at", TS_COL, nullable=False),
        sa.Column("last_at", TS_COL, nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_ssh_key_delivery"),
        sa.UniqueConstraint("delivery_uuid", name="uk_ssh_key_delivery_uuid"),
        sa.UniqueConstraint("key_uuid", "key_version", "thread_uuid", name="uk_ssh_key_delivery"),
    )
    op.create_index("ix_ssh_key_delivery_tenant_uuid", "ssh_key_delivery", ["tenant_uuid"])
    op.create_index("ix_ssh_key_delivery_key", "ssh_key_delivery", ["key_uuid", "last_at"])
    for name in (
        "credential_usage",
        "credential_host_trust",
        "credential_event",
        "credential_owner_setting",
        "credential_slot",
        "credential",
    ):
        op.drop_table(name)
