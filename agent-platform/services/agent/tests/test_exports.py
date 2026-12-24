"""给数据平台的导出视图：声明的来源表和列模型上都有，会话标题、智能体配置没放进去。"""

from __future__ import annotations

import export_views
from atlas_agent.db.models import Base
from atlas_agent.exports import EXPORTS


def test_views_match_the_declaration() -> None:
    assert export_views.problems(EXPORTS, Base.metadata) == []


def test_no_content_exported() -> None:
    sources = {c.expr or c.name for v in EXPORTS for c in v.columns}
    assert not sources & {"title", "latest_state", "draft_spec", "description"}
