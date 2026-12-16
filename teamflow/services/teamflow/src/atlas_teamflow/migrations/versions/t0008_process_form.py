"""process_form：流程表单（c4-model/teamflow/code-form.html）

    tf_process.form_values        流程表单的值 {字段标识: 存的值}
    tf_process_node.agent_uid     节点锁定的数字员工在用户中心的用户 id（数字员工调表单工具时核对）
    tf_team_agent.agent_uid       团队接入的数字员工的用户 id（接入、同步时从 Agent 平台读；存量的
                                  在团队页同步数字员工时补上）
    uq_tf_node_session_thread     按会话号找节点

表单定义在模板结构的 form 里（JSON），不建表；已发布的旧版本没有 form，按空表单处理。

Revision ID: t0008
Revises: t0007
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "t0008"
down_revision: str | Sequence[str] | None = "t0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tf_process",
        sa.Column(
            "form_values",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column("tf_process_node", sa.Column("agent_uid", sa.Uuid(), nullable=True))
    op.add_column("tf_team_agent", sa.Column("agent_uid", sa.Uuid(), nullable=True))
    op.create_index(
        "uq_tf_node_session_thread", "tf_node_session", ["atlas_thread_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("uq_tf_node_session_thread", table_name="tf_node_session")
    op.drop_column("tf_team_agent", "agent_uid")
    op.drop_column("tf_process_node", "agent_uid")
    op.drop_column("tf_process", "form_values")
