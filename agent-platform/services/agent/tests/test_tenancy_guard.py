from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "atlas_agent"

CORE_ALLOWED = {
    "repositories/carried_state.py",
    "repositories/skill_usage.py",
    "browser/login.py",
    "browser/host.py",
}

_RAW_SQL = re.compile(r"\b(?:sa\.)?text\(\s*[\"']")


def _sources() -> list[tuple[str, str]]:
    out = []
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        if rel.startswith(("migrations/", "db/models.py", "db/migration_types.py")):
            continue
        out.append((rel, path.read_text(encoding="utf-8")))
    return out


def test_no_raw_sql_in_business_code() -> None:
    hits = [rel for rel, src in _sources() if _RAW_SQL.search(src)]
    assert hits == [], f"业务代码里有原生 SQL（不受租户过滤）：{hits}"


def test_core_statements_only_where_registered_and_they_write_tenant() -> None:
    using = {rel for rel, src in _sources() if "__table__" in src}
    extra = sorted(using - CORE_ALLOWED)
    assert not extra, f"没登记的 Core 语句（不受租户过滤）：{extra}"
    for rel, src in _sources():
        if rel in CORE_ALLOWED:
            assert "tenant_uuid" in src, f"{rel} 的 Core 语句没写 tenant_uuid"
