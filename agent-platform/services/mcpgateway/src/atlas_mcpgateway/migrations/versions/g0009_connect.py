"""接入服务分成草稿和启用、连接失败、适用场景（agent-platform/doc/design/skill-mcp-manage-design.html）

Revision ID: g0009
Revises: g0008
Create Date: 2027-01-02

只加列、放宽约束，旧版实例照常能用：旧版不认识草稿，但草稿只有新版的页面会建，旧版的列表里多一行
停用样子的服务，不影响调用。secret_digest 改成可空：可用范围里可以先加还没有 Key 的成员。

影响改成「标注和名称按更重的算」。已有的工具在这里一次算好，开关不动：不然下一次同步会当成
「变成了会删除数据」，把正在用的工具停掉。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "g0009"
down_revision: str | Sequence[str] | None = "g0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)
_SERVICES = ("mcp_service", "mcp_platform_service")
_TOOLS = ("mcp_tool", "mcp_platform_tool")
_DELETE_WORDS = "delete|remove|destroy|drop|purge|erase|wipe|truncate|clear|uninstall"
_DELETES = (
    f"(name ~* '^({_DELETE_WORDS})([^a-z]|$)'"
    f" OR name ~ '^([Dd]elete|[Rr]emove|[Dd]estroy|[Dd]rop|[Pp]urge|[Ee]rase|[Ww]ipe|[Tt]runcate"
    f"|[Cc]lear|[Uu]ninstall)[A-Z]'"
    f" OR name ~ '^(删除|清空|清除|移除)')"
)


def upgrade() -> None:
    for table in _SERVICES:
        op.add_column(table, sa.Column("failing_since", _TS, nullable=True))
        op.add_column(
            table, sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0")
        )
        op.add_column(table, sa.Column("failure_kind", sa.String(24), nullable=True))
        op.drop_constraint("status", table, type_="check")
        op.create_check_constraint("status", table, "status IN ('draft','enabled','disabled')")
    op.add_column("mcp_service", sa.Column("draft_scope", postgresql.JSONB(), nullable=True))
    for table in _TOOLS:
        op.add_column(table, sa.Column("scene", sa.Text(), nullable=False, server_default=""))
        op.add_column(table, sa.Column("news", sa.String(16), nullable=True))
        op.execute(
            f"UPDATE {table} SET effect = 'destructive'"
            f" WHERE effect <> 'destructive' AND {_DELETES}"
        )
    op.alter_column("mcp_api_key", "secret_digest", existing_type=sa.String(64), nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM mcp_api_key WHERE secret_digest IS NULL")
    op.alter_column("mcp_api_key", "secret_digest", existing_type=sa.String(64), nullable=False)
    for table in _TOOLS:
        op.drop_column(table, "news")
        op.drop_column(table, "scene")
    op.drop_column("mcp_service", "draft_scope")
    op.execute("DELETE FROM mcp_service WHERE status = 'draft'")
    for table in _SERVICES:
        op.drop_constraint("status", table, type_="check")
        op.create_check_constraint("status", table, "status IN ('enabled','disabled')")
        op.drop_column(table, "failure_kind")
        op.drop_column(table, "failure_count")
        op.drop_column(table, "failing_since")
