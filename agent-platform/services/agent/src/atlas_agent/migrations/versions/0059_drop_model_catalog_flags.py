"""删掉 model_catalog 里不再读的四个能力列

Revision ID: 0059_drop_model_catalog_flags
Revises: 0058_model_params
Create Date: 2026-12-20

模型参数改成按模型平台登记的 key-value 传（0058）之后，思考、力度、温度能不能传由模型平台的登记决定，
supports_thinking / supports_adaptive_thinking / supports_effort / supports_temperature 没人读了。
上下文窗口、最大输出、缓存相关的列还在用，保留。

回退：四列加回来，一律 false（原值是早期手工实测填的，回退后也没人读）。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0059_drop_model_catalog_flags"
down_revision: str | Sequence[str] | None = "0058_model_params"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = (
    "supports_thinking",
    "supports_adaptive_thinking",
    "supports_effort",
    "supports_temperature",
)


def upgrade() -> None:
    for name in _COLUMNS:
        op.drop_column("model_catalog", name)


def downgrade() -> None:
    for name in _COLUMNS:
        op.add_column(
            "model_catalog",
            sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()),
        )
