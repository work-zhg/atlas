from __future__ import annotations

import importlib
from uuid import UUID

import mock_alembic
import pytest
from atlas_skill.db.models import SkillVersion
from atlas_skill.db.session import get_sessionmaker
from skill_testkit import Desk, skill_files
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError


async def test_one_draft_per_skill_is_enforced_by_the_database(desk: Desk) -> None:
    await desk.upload(skill_files())
    async with get_sessionmaker()() as session:
        row = await session.scalar(select(SkillVersion))
        assert row is not None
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
        with pytest.raises(IntegrityError, match="uq_skill_version_draft"):
            await session.flush()


def test_c0006_backfills_row_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    module = importlib.import_module("atlas_skill.migrations.versions.c0006_row_keys")
    monkeypatch.setattr(module, "_pk_name", lambda table: f"pk_{table}")
    op = mock_alembic.run(module, answers={"SELECT ctid::text FROM skill": [{"ctid": "(0,1)"}]})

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


def test_c0008_turns_waiting_uploads_into_drafts() -> None:
    module = importlib.import_module("atlas_skill.migrations.versions.c0008_drafts")
    kinds = {
        "SKILL.md": "doc",
        "scripts/a": "script",
        "lib/b.py": "script",
        "requirements.txt": "dependency",
        "package.json": "dependency",
        "assets/Logo.PNG": "binary",
        "scripts/template.docx": "binary",
    }
    assert {path: module._kind({"path": path}) for path in kinds} == kinds
    assert module._kind({"path": "bin/run", "executable": True}) == "script"
