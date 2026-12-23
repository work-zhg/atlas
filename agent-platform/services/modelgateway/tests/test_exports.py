"""给数据平台的导出视图：声明的视图和列都在库里，敏感的列没放进去。"""

from __future__ import annotations

from atlas_dataexport import check
from atlas_modelgateway.db.session import get_engine
from atlas_modelgateway.exports import EXPORTS
from atlas_modelgateway.shared.kernel import ErrorCategory
from sqlalchemy import text


async def test_views_match_the_declaration() -> None:
    async with get_engine().connect() as conn:
        assert await conn.run_sync(check, EXPORTS) == []


def test_no_secrets_exported() -> None:
    sources = {c.expr or c.name for v in EXPORTS for c in v.columns}
    hidden = {"secret", "secret_kms", "secret_digest", "secret_tail", "prev_digest"}
    assert not sources & (hidden | {"attempts", "price", "notes"})


async def test_every_error_category_has_a_readable_name() -> None:
    """报表里直接显示它：新加一种类别没起名字，这里就报错。"""
    column = next(c for v in EXPORTS for c in v.columns if c.name == "error_name")
    codes = ", ".join(f"('{c.value}')" for c in ErrorCategory)
    async with get_engine().connect() as conn:
        rows = await conn.execute(
            text(f"SELECT error_category, {column.expr} FROM (VALUES {codes}) t(error_category)")
        )
        names = {code: name for code, name in rows}
    assert names == {c.value: c.title for c in ErrorCategory}
    assert not set(names) & set(names.values())
