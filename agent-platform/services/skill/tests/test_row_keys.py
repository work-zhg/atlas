"""表按约定改成自增 id + uuid（迁移 c0006）；待审查用部分唯一索引兜底。"""

from __future__ import annotations

import importlib
from uuid import UUID

import mock_alembic
import pytest
from atlas_skill.check.package import RawPackage
from atlas_skill.db.models import SkillVersion
from atlas_skill.db.session import get_sessionmaker
from atlas_skill.versions.service import SkillService
from skill_testkit import skill_files
from sqlalchemy.exc import IntegrityError


async def test_one_pending_upload_per_skill_is_enforced_by_the_database(storage, settings) -> None:  # type: ignore[no-untyped-def]
    """服务先查再插；两个并发上传都查到「没有待审查的」时，部分唯一索引挡掉后到的那个。"""
    async with get_sessionmaker()() as session:
        svc = SkillService(session=session, storage=storage, settings=settings)
        row = await svc.ingest(RawPackage(files=skill_files()), source="tenant", actor="alice")
        twin = {c: getattr(row, c) for c in ("description", "frontmatter", "content_hash")}
        session.add(
            SkillVersion(
                skill_uuid=row.skill_uuid,
                status="pending_review",
                storage_key="x/",
                size_bytes=0,
                file_count=0,
                has_scripts=False,
                files=[],
                scan_result={},
                uploaded_by="bob",
                **twin,
            )
        )
        with pytest.raises(IntegrityError, match="uq_skill_version_pending"):
            await session.flush()


def test_c0006_backfills_row_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """c0005 → c0006：上传 id 原值保留成 uuid，版本按 (租户, slug) 接上技能的 uuid，
    审计的 at 成 created_at；新列都是先补数据再设非空。"""
    module = importlib.import_module("atlas_skill.migrations.versions.c0006_row_keys")
    monkeypatch.setattr(module, "_pk_name", lambda table: f"pk_{table}")
    op = mock_alembic.run(module, answers={"SELECT ctid::text FROM skill": [{"ctid": "(0,1)"}]})

    # 技能原来没有 uuid：每一行补一个
    (_, params) = next(s for s in op.statements if s[0].startswith("UPDATE skill SET uuid"))
    assert params["k"] == "(0,1)" and isinstance(params["u"], UUID)
    renamed = {
        (args[0], args[1]): kw["new_column_name"]
        for name, args, kw in op.calls
        if name == "alter_column" and "new_column_name" in kw
    }
    assert renamed == {
        ("skill_version", "id"): "uuid",
        ("skill_audit", "id"): "uuid",
        ("skill_audit", "at"): "created_at",
        ("market_skill_version", "id"): "uuid",
    }
    for table, column, source in (
        ("skill_version", "skill_uuid", "skill"),
        ("market_skill_version", "market_skill_uuid", "market_skill"),
    ):
        steps = op.steps(table)
        fill = next(i for i, s in enumerate(steps) if f"SET {column} = s.uuid FROM {source} s" in s)
        assert "s.slug = v.slug" in steps[fill]
        assert ("s.tenant_uuid = v.tenant_uuid" in steps[fill]) == (table == "skill_version")
        order = [f"add_column {column}", steps[fill], f"alter_column {column}", "drop_column slug"]
        assert [s for s in steps if s in order] == order
