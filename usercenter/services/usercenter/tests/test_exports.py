from __future__ import annotations

import export_views
from atlas_usercenter.db.models import Base
from atlas_usercenter.exports import EXPORTS


def test_views_match_the_declaration() -> None:
    assert {v.name for v in EXPORTS} == {"tenant", "user", "dept"}
    assert export_views.problems(EXPORTS, Base.metadata) == []
    assert all(v.source in Base.metadata.tables for v in EXPORTS)


def test_no_contact_details_exported() -> None:
    sources = {c.expr or c.name for v in EXPORTS for c in v.columns}
    assert not sources & {"account", "email", "phone", "last_login_at", "last_login_ip"}
