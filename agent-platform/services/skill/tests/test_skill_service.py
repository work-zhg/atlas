from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
from atlas_skill.check.package import RawPackage
from atlas_skill.db.session import get_sessionmaker
from atlas_skill.errors import Conflict, Invalid, NotFound
from atlas_skill.store.layout import StorageLayout
from atlas_skill.versions.service import SkillService
from skill_testkit import TEST_TENANT, Desk, skill_files


@pytest.fixture
async def svc(storage, settings) -> AsyncIterator[SkillService]:  # type: ignore[no-untyped-def]
    async with get_sessionmaker()() as session:
        yield SkillService(session=session, storage=storage, settings=settings)
        await session.commit()


async def test_published_package_lives_under_tenant(svc: SkillService, desk: Desk, storage) -> None:  # type: ignore[no-untyped-def]
    row = await desk.release(skill_files())
    assert row.storage_key == StorageLayout.published("demo", 1) == f"{TEST_TENANT}/_skills/demo/1/"
    assert storage.list_keys(f"{TEST_TENANT}/_skills/demo/1/") == [
        f"{TEST_TENANT}/_skills/demo/1/SKILL.md"
    ]
    assert (await svc.runtime_version("demo", 1)).storage_key == row.storage_key


async def test_status_transitions(svc: SkillService, desk: Desk) -> None:
    await desk.release(skill_files())
    assert (
        await svc.change_status("demo", 1, action="disable", actor="a", reason=None)
    ).status == "disabled"
    assert (
        await svc.change_status("demo", 1, action="enable", actor="a", reason=None)
    ).status == "published"
    with pytest.raises(Invalid, match="原因"):
        await svc.change_status("demo", 1, action="revoke", actor="a", reason=None)
    revoked = await svc.change_status("demo", 1, action="revoke", actor="a", reason="脚本外传数据")
    assert revoked.status == "revoked"
    with pytest.raises(Conflict):
        await svc.change_status("demo", 1, action="enable", actor="a", reason=None)
    assert [(r.slug, r.version) for r in await svc.revoked()] == [("demo", 1)]


async def test_catalog_hides_drafts_and_latest_is_published_only(
    svc: SkillService, desk: Desk
) -> None:
    await desk.upload(skill_files(name="draft-only"))
    await desk.release(skill_files())
    await desk.release(skill_files(body="v2\n"))
    await svc.change_status("demo", 2, action="disable", actor="a", reason=None)

    catalog = {c.slug: c for c in await svc.catalog()}
    assert "draft-only" not in catalog
    assert catalog["demo"].latest == 1
    assert [(v.version, v.status) for v in catalog["demo"].versions] == [
        (1, "published"),
        (2, "disabled"),
    ]

    with pytest.raises(NotFound):
        await svc.runtime_version("draft-only", 1)
    assert (await svc.runtime_version("demo", 2)).status == "disabled"


async def test_publish_clears_residue_from_failed_attempt(desk: Desk, storage) -> None:  # type: ignore[no-untyped-def]
    storage.put_tree(StorageLayout.published("demo", 1), {"stale.md": b"left over"})
    await desk.release(skill_files())
    expected = [f"{TEST_TENANT}/_skills/demo/1/SKILL.md"]
    assert storage.list_keys(StorageLayout.published("demo", 1)) == expected


async def test_adopt_existing_package(svc: SkillService, storage) -> None:  # type: ignore[no-untyped-def]
    storage.put_tree(StorageLayout.legacy("legacy", 3), skill_files(name="legacy") | {"a.py": b"x"})
    row = await svc.adopt("legacy", 3, actor="ops")
    assert (row.status, row.version, row.has_scripts, row.file_count) == ("published", 3, True, 2)
    assert row.storage_key == "_skills/legacy/3/"
    with pytest.raises(Conflict):
        await svc.adopt("legacy", 3, actor="ops")
    with pytest.raises(NotFound):
        await svc.adopt("legacy", 9, actor="ops")


async def test_adopt_rejects_name_mismatch(svc: SkillService, storage) -> None:  # type: ignore[no-untyped-def]
    storage.put_tree(StorageLayout.legacy("dir-name", 1), skill_files(name="other-name"))
    with pytest.raises(Invalid, match="不一致"):
        await svc.adopt("dir-name", 1, actor="ops")


async def test_read_file_only_listed_paths(svc: SkillService, desk: Desk) -> None:
    await desk.release(skill_files())
    assert (await svc.read_file("demo", 1, "SKILL.md")).startswith(b"---")
    with pytest.raises(NotFound):
        await svc.read_file("demo", 1, "../../etc/passwd")


async def test_concurrent_uploads_leave_one_draft(desk: Desk) -> None:
    await desk.release(skill_files())

    async def upload(body: str) -> str:
        try:
            async with desk.drafts() as drafts:
                await drafts.upload(RawPackage(files=skill_files(body=body)))
        except Conflict:
            return "conflict"
        return "draft"

    assert "draft" in await asyncio.gather(upload("x\n"), upload("y\n"))
    async with desk.drafts() as drafts:
        assert len(await drafts.repo.drafts()) == 1
