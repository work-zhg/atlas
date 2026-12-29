"""智能体按发起人的语言和时区说话，失败原因、确认理由能按各人的语言显示

Revision ID: 0066_languages
Revises: 0065_bot_live
Create Date: 2026-12-29

只加列：
    app_user.locale、timezone              从用户中心同步来的语言和时区
    run.locale、timezone                   这一轮用的语言和时区，开始以后不变；空 = 中文、按平台时区
    run.error_message_text                 失败原因的词条和变量，error_message 仍是当时的中文
    approval.reason_text                   要确认的理由，同上
    credential_repo_key.error_text         登记公钥失败的原因，同上
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL

revision: str = "0066_languages"
down_revision: str | Sequence[str] | None = "0065_bot_live"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEXTS = (
    ("run", "error_message_text"),
    ("approval", "reason_text"),
    ("credential_repo_key", "error_text"),
)


def upgrade() -> None:
    op.add_column(
        "app_user", sa.Column("locale", sa.String(16), server_default="zh-CN", nullable=False)
    )
    op.add_column(
        "app_user",
        sa.Column("timezone", sa.String(64), server_default="Asia/Shanghai", nullable=False),
    )
    op.add_column("run", sa.Column("locale", sa.String(16), nullable=True))
    op.add_column("run", sa.Column("timezone", sa.String(64), nullable=True))
    for table, column in _TEXTS:
        op.add_column(table, sa.Column(column, JSON_COL, nullable=True))


def downgrade() -> None:
    for table, column in reversed(_TEXTS):
        op.drop_column(table, column)
    op.drop_column("run", "timezone")
    op.drop_column("run", "locale")
    op.drop_column("app_user", "timezone")
    op.drop_column("app_user", "locale")
