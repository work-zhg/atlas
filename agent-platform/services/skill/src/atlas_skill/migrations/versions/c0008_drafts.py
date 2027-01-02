"""技能先存成草稿：检查结果和批准按文件内容记，等审核的变回上传人的草稿

Revision ID: c0008_drafts
Revises: c0007_retire_default_install
Create Date: 2027-01-02

方案见 agent-platform/doc/design/skill-mcp-manage-design.html 第 4、5、12 节。

    skill_version        加来源、基于哪一版、检查到哪了、申请审批的理由；一个技能只能有一份没发布的
    skill_check_result   一份内容的检查结果：按种类 + 指纹记，企业内共用
    skill_approval       批准过的风险：按技能 + 检查项 + 指纹记，内容不变就不用再批

正在等审核的变成上传人的草稿，重新检查，没有风险就能直接发布。已经发布的不动。
"""

from __future__ import annotations

import posixpath
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c0008_drafts"
down_revision: str | Sequence[str] | None = "c0007_retire_default_install"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB()
UNPUBLISHED = "status IN ('draft','pending_review')"
STATUSES = ("draft", "pending_review", "rejected", "published", "disabled", "revoked")
SCRIPT_EXT = (".py", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".ps1")
BINARY_EXT = (
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".pdf", ".zip", ".gz", ".tar",
    ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".ttf", ".otf", ".woff", ".woff2",
    ".mp3", ".mp4", ".wav", ".sqlite", ".db",
)  # fmt: skip
DEPENDENCY_FILES = ("package.json", "pipfile", "environment.yml", "environment.yaml")


def _kind(file: dict[str, Any]) -> str:
    path = str(file["path"])
    name = posixpath.basename(path).lower()
    if name.endswith(BINARY_EXT):
        return "binary"
    if name in DEPENDENCY_FILES or (name.startswith("requirements") and name.endswith(".txt")):
        return "dependency"
    if path.startswith("scripts/") or name.endswith(SCRIPT_EXT) or file.get("executable"):
        return "script"
    return "doc"


def _quoted(values: Sequence[str]) -> str:
    return ",".join(f"'{v}'" for v in values)


def _row_columns() -> list[sa.Column[Any]]:
    return [
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("uuid", sa.Uuid(), nullable=False),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.add_column(
        "skill_version",
        sa.Column("origin", sa.String(16), nullable=False, server_default="upload"),
    )
    op.add_column("skill_version", sa.Column("base_version", sa.Integer(), nullable=True))
    op.add_column(
        "skill_version",
        sa.Column("check_state", sa.String(16), nullable=False, server_default="done"),
    )
    op.add_column(
        "skill_version", sa.Column("check_claimed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("skill_version", sa.Column("submit_reason", sa.Text(), nullable=True))
    op.add_column(
        "skill_version", sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.alter_column("skill_version", "origin", server_default=None)
    op.alter_column("skill_version", "check_state", server_default=None)

    op.drop_constraint(op.f("ck_skill_version_status_enum"), "skill_version", type_="check")
    op.create_check_constraint(
        op.f("ck_skill_version_status_enum"), "skill_version", f"status IN ({_quoted(STATUSES)})"
    )
    op.drop_constraint(
        op.f("ck_skill_version_released_has_version"), "skill_version", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_skill_version_released_has_version"),
        "skill_version",
        "version IS NOT NULL OR status IN ('draft','pending_review','rejected')",
    )
    op.drop_index("uq_skill_version_pending", table_name="skill_version")
    op.create_index(
        "uq_skill_version_draft",
        "skill_version",
        ["skill_uuid"],
        unique=True,
        postgresql_where=sa.text(UNPUBLISHED),
    )

    bind = op.get_bind()
    version = sa.table(
        "skill_version",
        sa.column("id", sa.BigInteger()),
        sa.column("status", sa.String()),
        sa.column("check_state", sa.String()),
        sa.column("files", JSONB),
    )
    waiting = bind.execute(
        sa.select(version.c.id, version.c.files).where(version.c.status == "pending_review")
    ).all()
    for row_id, files in waiting:
        bind.execute(
            sa.update(version)
            .where(version.c.id == row_id)
            .values(
                status="draft",
                check_state="pending",
                files=[{**f, "kind": _kind(f)} for f in files],
            )
        )

    op.create_table(
        "skill_check_result",
        *_row_columns(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("fingerprint", sa.String(80), nullable=False),
        sa.Column("rules_version", sa.Integer(), nullable=False),
        sa.Column("findings", JSONB, nullable=False),
        sa.Column("model_state", sa.String(16), nullable=False),
        sa.Column("model_findings", JSONB, nullable=False),
        sa.Column("model_problem", JSONB, nullable=False),
        sa.CheckConstraint(
            "model_state IN ('none','done','too_large','unavailable')",
            name=op.f("ck_skill_check_result_model_state"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_skill_check_result"),
        sa.UniqueConstraint("uuid", name="uq_skill_check_result_uuid"),
        sa.UniqueConstraint(
            "tenant_uuid",
            "kind",
            "fingerprint",
            name="uq_skill_check_result_tenant_uuid_kind_fingerprint",
        ),
    )
    op.create_index(
        "ix_skill_check_result_tenant_uuid", "skill_check_result", ["tenant_uuid"], unique=False
    )
    op.create_table(
        "skill_approval",
        *_row_columns(),
        sa.Column("skill_uuid", sa.Uuid(), nullable=False),
        sa.Column("item", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("fingerprint", sa.String(80), nullable=False),
        sa.Column("unchecked", sa.Boolean(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("approved_by", sa.String(255), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_skill_approval"),
        sa.UniqueConstraint("uuid", name="uq_skill_approval_uuid"),
        sa.UniqueConstraint(
            "skill_uuid",
            "item",
            "kind",
            "fingerprint",
            "unchecked",
            name="uq_skill_approval_grant",
        ),
    )
    op.create_index(
        "ix_skill_approval_tenant_uuid", "skill_approval", ["tenant_uuid"], unique=False
    )


def downgrade() -> None:
    op.drop_table("skill_approval")
    op.drop_table("skill_check_result")
    op.execute("UPDATE skill_version SET status = 'pending_review' WHERE status = 'draft'")
    op.drop_index("uq_skill_version_draft", table_name="skill_version")
    op.create_index(
        "uq_skill_version_pending",
        "skill_version",
        ["skill_uuid"],
        unique=True,
        postgresql_where=sa.text("status = 'pending_review'"),
    )
    op.drop_constraint(
        op.f("ck_skill_version_released_has_version"), "skill_version", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_skill_version_released_has_version"),
        "skill_version",
        "version IS NOT NULL OR status IN ('pending_review','rejected')",
    )
    op.drop_constraint(op.f("ck_skill_version_status_enum"), "skill_version", type_="check")
    op.create_check_constraint(
        op.f("ck_skill_version_status_enum"),
        "skill_version",
        f"status IN ({_quoted(STATUSES[1:])})",
    )
    for column in (
        "submitted_at",
        "submit_reason",
        "check_claimed_at",
        "check_state",
        "base_version",
        "origin",
    ):
        op.drop_column("skill_version", column)
