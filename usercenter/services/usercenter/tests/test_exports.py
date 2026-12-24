"""给数据平台的导出视图：声明里写的表和列，模型上都有；联系方式没放进去；停用的人和数字员工都在。

★ 视图真的建出来要连数据库，由迁移做（migrations/env.py），这里只对声明和模型。
"""

from __future__ import annotations

import export_views
from atlas_usercenter.db.models import Base
from atlas_usercenter.exports import EXPORTS


def test_views_match_the_declaration() -> None:
    assert {v.name for v in EXPORTS} == {"user", "dept"}
    assert export_views.problems(EXPORTS, Base.metadata) == []
    # 来源就是整张表，没有筛选条件：停用的人、数字员工都在里面
    assert all(v.source in Base.metadata.tables for v in EXPORTS)


def test_no_contact_details_exported() -> None:
    sources = {c.expr or c.name for v in EXPORTS for c in v.columns}
    assert not sources & {"account", "email", "phone", "last_login_at", "last_login_ip"}
