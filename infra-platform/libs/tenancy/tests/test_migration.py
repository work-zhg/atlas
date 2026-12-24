"""给老表加租户的迁移步骤：做什么、按什么次序。"""

from __future__ import annotations

from uuid import UUID

import sqlalchemy as sa
from atlas_tenancy import migration
from mock_alembic import MockOp

FIRST = UUID("0197c1a0-0000-7000-8000-000000000001")


def test_old_rows_get_a_tenant_before_the_column_becomes_required() -> None:
    op = MockOp({})
    migration.add_tenant(op, "agent", backfill=FIRST)
    assert [name for name, *_ in op.calls] == [
        "add_column",
        "execute",
        "alter_column",
        "create_index",
    ]
    added = next(a for _, args, _ in op.calls for a in args if isinstance(a, sa.Column))
    assert (added.name, added.nullable) == ("tenant_uuid", True)
    assert op.statements[0][0].startswith("UPDATE agent SET tenant_uuid=")
    assert op.calls[2][2]["nullable"] is False
    assert op.calls[3][1] == ("ix_agent_tenant_uuid", "agent", ["tenant_uuid"])

    back = MockOp({})
    migration.drop_tenant(back, "agent")
    assert back.steps("agent") == ["drop_column tenant_uuid"]
    assert back.calls[0] == ("drop_index", ("ix_agent_tenant_uuid",), {"table_name": "agent"})


def test_a_name_is_unique_within_its_tenant() -> None:
    op = MockOp({})
    new = migration.scope_unique(op, "agent", "uk_agent_slug", ["slug"])
    assert new == "uq_agent_tenant_uuid_slug"
    assert [(name, args) for name, args, _ in op.calls] == [
        ("drop_constraint", ("uk_agent_slug", "agent")),
        ("create_unique_constraint", (new, "agent", ["tenant_uuid", "slug"])),
    ]
    # 原来没有约束的表只加新的
    fresh = MockOp({})
    assert migration.scope_unique(fresh, "device", None, ["code"], name="uk_device") == "uk_device"
    assert [name for name, *_ in fresh.calls] == ["create_unique_constraint"]

    back = MockOp({})
    migration.unscope_unique(back, "agent", new, "uk_agent_slug", ["slug"])
    assert back.calls[1][1] == ("uk_agent_slug", "agent", ["slug"])
