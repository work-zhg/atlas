"""给数据平台的导出视图：声明的视图和列都在库里，会话标题、智能体配置没放进去。"""

from __future__ import annotations

from atlas_agent.db.session import get_engine
from atlas_agent.exports import EXPORTS
from atlas_dataexport import check


async def test_views_match_the_declaration() -> None:
    async with get_engine().connect() as conn:
        assert await conn.run_sync(check, EXPORTS) == []


def test_no_content_exported() -> None:
    sources = {c.expr or c.name for v in EXPORTS for c in v.columns}
    assert not sources & {"title", "latest_state", "draft_spec", "description"}
