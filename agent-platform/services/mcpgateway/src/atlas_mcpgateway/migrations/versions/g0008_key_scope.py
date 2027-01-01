"""Key 能用什么、绑定谁，记在网关自己的表里（agent-platform/doc/design/mcp-key-design.html）

Revision ID: g0008
Revises: g0007
Create Date: 2027-01-01

以前给每把 Key 在用户中心建一个数字员工（替身），范围授给它。这里只加表和列，不搬数据：
搬要读用户中心，由命令 move-keys 逐把搬。moved 默认 false：旧版实例在滚动更新期间插入的 Key
也还是按替身判断，同样要搬。subject_uid 改成可空：新的 Key 没有替身；全部搬完、替身注销以后，
下一版再删 subject_uid、moved 两列和 mcp_data_object 里的 McpTool。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "g0008"
down_revision: str | Sequence[str] | None = "g0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "mcp_key_scope",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("uuid", sa.Uuid(), nullable=False, unique=True),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("key_uuid", sa.Uuid(), nullable=False),
        sa.Column("service_uuid", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(128), nullable=False),
        sa.UniqueConstraint("key_uuid", "service_uuid", "tool_name"),
    )
    op.create_index(None, "mcp_key_scope", ["tenant_uuid"])
    op.create_index(None, "mcp_key_scope", ["service_uuid"])
    op.add_column("mcp_api_key", sa.Column("client_uid", sa.Uuid(), nullable=True))
    op.add_column(
        "mcp_api_key",
        sa.Column("moved", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column("mcp_api_key", "subject_uid", existing_type=sa.Uuid(), nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM mcp_api_key WHERE subject_uid IS NULL")
    op.alter_column("mcp_api_key", "subject_uid", existing_type=sa.Uuid(), nullable=False)
    op.drop_column("mcp_api_key", "moved")
    op.drop_column("mcp_api_key", "client_uid")
    op.drop_table("mcp_key_scope")
