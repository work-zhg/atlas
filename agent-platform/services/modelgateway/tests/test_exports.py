"""给数据平台的导出视图：声明的视图和列都在库里，敏感的列没放进去。"""

from __future__ import annotations

from atlas_dataexport import check
from atlas_modelgateway.db.session import get_engine
from atlas_modelgateway.exports import EXPORTS


async def test_views_match_the_declaration() -> None:
    async with get_engine().connect() as conn:
        assert await conn.run_sync(check, EXPORTS) == []


def test_no_secrets_exported() -> None:
    sources = {c.expr or c.name for v in EXPORTS for c in v.columns}
    hidden = {"secret", "secret_kms", "secret_digest", "secret_tail", "prev_digest"}
    assert not sources & (hidden | {"attempts", "price", "notes"})
