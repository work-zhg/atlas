"""给数据平台的导出视图：声明的视图和列都在库里，联系方式没放进去；停用的人和数字员工都在。"""

from __future__ import annotations

from atlas_dataexport import check
from atlas_usercenter.db.session import get_engine
from atlas_usercenter.exports import EXPORTS


async def test_views_match_the_declaration() -> None:
    async with get_engine().connect() as conn:
        assert await conn.run_sync(check, EXPORTS) == []
        rows = (await conn.exec_driver_sql('SELECT user_name, user_type FROM export."user"')).all()
        assert [tuple(r) for r in rows] == [("管理员", "human")]


def test_no_contact_details_exported() -> None:
    sources = {c.expr or c.name for v in EXPORTS for c in v.columns}
    assert not sources & {"account", "email", "phone", "last_login_at", "last_login_ip"}
