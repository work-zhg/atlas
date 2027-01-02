from __future__ import annotations

import pytest
from atlas_skill.check.package import RawPackage, ScanBlocked
from atlas_skill.errors import Conflict, Invalid, NotFound
from atlas_skill.schemas import FixIn
from atlas_skill.store.layout import StorageLayout
from skill_testkit import ALICE, BOSS, CAROL, TEST_TENANT, Desk, FakeModel, skill_files

SECRET = {"scripts/run.py": b'import sys\n\nDB_PASSWORD = "demo_sales2026"\n'}
DRAFTS = f"{TEST_TENANT}/_skills_drafts/"


async def test_a_clean_package_is_published_without_anyone(desk: Desk, storage) -> None:  # type: ignore[no-untyped-def]
    await desk.upload(skill_files(), check=False)
    assert await desk.stage() == "checking"
    async with desk.drafts() as drafts:
        with pytest.raises(Conflict, match="正在检查"):
            await drafts.publish("demo")
    await desk.check()
    assert await desk.stage() == "ready"
    async with desk.drafts() as drafts:
        row = await drafts.publish("demo")
    assert (row.status, row.version, row.published_by) == ("published", 1, "alice")
    assert row.storage_key == StorageLayout.published("demo", 1)
    assert storage.list_keys(DRAFTS) == []
    assert "secret" in row.scan_result["passed"]


async def test_a_risk_blocks_publishing_until_it_is_fixed(desk: Desk) -> None:
    await desk.upload(skill_files(extra=SECRET))
    assert await desk.stage() == "risky"
    async with desk.drafts() as drafts:
        with pytest.raises(Conflict, match="1 处"):
            await drafts.publish("demo")
        await drafts.apply_fixes("demo", [FixIn(path="scripts/run.py", id="secret:3")])
    assert await desk.stage() == "checking"
    await desk.check()
    assert await desk.stage() == "ready"
    async with desk.drafts() as drafts:
        text = (await drafts.read_file("demo", "scripts/run.py")).decode()
        assert 'os.environ["DB_PASSWORD"]' in text
        with pytest.raises(Conflict, match="已经改过"):
            await drafts.apply_fixes("demo", [FixIn(path="scripts/run.py", id="secret:3")])
        assert (await drafts.publish("demo")).version == 1


async def test_a_risk_kept_on_purpose_needs_approval(desk: Desk) -> None:
    await desk.upload(skill_files(extra=SECRET))
    async with desk.drafts() as drafts:
        await drafts.submit("demo", "只读账号，仅限内网使用")
    assert await desk.stage() == "in_review"
    async with desk.drafts() as drafts:
        with pytest.raises(Conflict, match="撤回"):
            await drafts.edit_file("demo", "SKILL.md", "x")
        with pytest.raises(Conflict, match="撤回"):
            await drafts.publish("demo")
    async with desk.drafts(BOSS) as drafts:
        await drafts.approve("demo")
    assert await desk.stage() == "ready"
    async with desk.drafts() as drafts:
        row = await drafts.publish("demo")
    assert row.reviewed_by == "boss"
    assert [f["item"] for f in row.scan_result["approved"]] == ["secret"]
    assert "demo_sales2026" not in str(row.scan_result)


async def test_an_approved_file_needs_no_second_approval(desk: Desk) -> None:
    await desk.upload(skill_files(extra=SECRET))
    async with desk.drafts() as drafts:
        await drafts.submit("demo", "内网使用")
    async with desk.drafts(BOSS) as drafts:
        await drafts.approve("demo")
    async with desk.drafts() as drafts:
        await drafts.publish("demo")

    await desk.upload(skill_files(extra=SECRET, body="# 第二版\n"))
    assert await desk.stage() == "ready"
    changed = {"scripts/run.py": SECRET["scripts/run.py"] + b"print(1)\n"}
    await desk.upload(skill_files(extra=changed))
    assert await desk.stage() == "risky"


async def test_rejected_draft_goes_back_with_the_note(desk: Desk) -> None:
    await desk.upload(skill_files(extra=SECRET))
    async with desk.drafts() as drafts:
        await drafts.submit("demo", "内网使用")
    async with desk.drafts(BOSS) as drafts:
        await drafts.reject("demo", "口令换成环境变量")
        with pytest.raises(Conflict, match="刷新"):
            await drafts.approve("demo")
    async with desk.drafts() as drafts:
        draft = await drafts.read("demo")
        assert (draft.status, draft.review_note) == ("draft", "口令换成环境变量")
        await drafts.edit_file("demo", "scripts/run.py", "import sys\n")
    await desk.check()
    assert await desk.stage() == "ready"


async def test_withdrawing_unlocks_the_draft(desk: Desk) -> None:
    await desk.upload(skill_files(extra=SECRET))
    async with desk.drafts() as drafts:
        await drafts.submit("demo", "内网使用")
        await drafts.withdraw("demo")
        assert (await drafts.read("demo")).editing
    async with desk.drafts(BOSS) as drafts:
        with pytest.raises(Conflict, match="刷新"):
            await drafts.approve("demo")


async def test_no_approval_when_there_is_nothing_to_approve(desk: Desk) -> None:
    await desk.upload(skill_files())
    async with desk.drafts() as drafts:
        with pytest.raises(Conflict, match="没有风险"):
            await drafts.submit("demo", "x")


async def test_a_manager_may_approve_their_own(desk: Desk) -> None:
    await desk.upload(skill_files(extra=SECRET), BOSS)
    async with desk.drafts(BOSS) as drafts:
        await drafts.submit("demo", "内网使用")
        await drafts.approve("demo")
        assert (await drafts.publish("demo")).reviewed_by == "boss"


async def test_only_one_draft_and_only_its_owner_sees_it(desk: Desk) -> None:
    await desk.release(skill_files())
    await desk.upload(skill_files(extra=SECRET))

    async def names(_: object) -> dict[str, str]:
        return {"alice": "林晓"}

    async with desk.drafts(CAROL) as drafts:
        drafts.names = names
        with pytest.raises(NotFound):
            await drafts.read("demo")
        with pytest.raises(Conflict, match="林晓 正在修改"):
            await drafts.upload(RawPackage(files=skill_files(body="我也改\n")))
        with pytest.raises(Conflict, match="林晓 正在修改"):
            await drafts.describe("demo", "新的描述")
        with pytest.raises(NotFound):
            await drafts.discard("demo")
    async with desk.drafts(BOSS) as drafts:
        with pytest.raises(NotFound):
            await drafts.read("demo")
    async with desk.drafts() as drafts:
        await drafts.submit("demo", "内网使用")
    async with desk.drafts(BOSS) as drafts:
        assert (await drafts.read("demo")).uploaded_by == "alice"


async def test_uploading_again_replaces_my_draft(desk: Desk, storage) -> None:  # type: ignore[no-untyped-def]
    first = await desk.upload(skill_files(extra=SECRET))
    second = await desk.upload(skill_files(body="改好了\n"))
    assert first == second
    assert await desk.stage() == "ready"
    assert [k.rsplit("/", 1)[1] for k in storage.list_keys(DRAFTS)] == ["SKILL.md"]


async def test_a_manager_drops_a_stale_draft(desk: Desk, storage) -> None:  # type: ignore[no-untyped-def]
    await desk.upload(skill_files(extra=SECRET))
    async with desk.drafts(BOSS) as drafts:
        await drafts.discard("demo")
    assert storage.list_keys(DRAFTS) == []
    async with desk.drafts() as drafts:
        assert await drafts.repo.skills() == []
    await desk.release(skill_files())
    await desk.upload(skill_files(body="第二版\n"))
    async with desk.drafts() as drafts:
        await drafts.discard("demo")
        assert [s.slug for s in await drafts.repo.skills()] == ["demo"]


async def test_versions_have_no_gaps(desk: Desk) -> None:
    await desk.release(skill_files())
    await desk.upload(skill_files(body="不要了\n"))
    async with desk.drafts() as drafts:
        await drafts.discard("demo")
    assert (await desk.release(skill_files(body="第二版\n"))).version == 2


async def test_same_content_and_wrong_target_are_refused(desk: Desk) -> None:
    await desk.release(skill_files())
    async with desk.drafts() as drafts:
        with pytest.raises(Conflict, match="完全相同"):
            await drafts.upload(RawPackage(files=skill_files()))
        with pytest.raises(Invalid, match="不是 report"):
            await drafts.upload(RawPackage(files=skill_files(body="x\n")), expected="report")


async def test_better_description_makes_a_light_draft(desk: Desk, model: FakeModel) -> None:
    await desk.upload(skill_files(extra=SECRET))
    async with desk.drafts() as drafts:
        await drafts.submit("demo", "内网使用")
    async with desk.drafts(BOSS) as drafts:
        await drafts.approve("demo")
    async with desk.drafts() as drafts:
        await drafts.publish("demo")
    before = len(model.asked)

    async with desk.drafts(CAROL) as drafts:
        draft = await drafts.describe("demo", "查询销售数据。用户问卖了多少时使用。")
        assert (draft.origin, draft.base_version, draft.uploaded_by) == ("description", 1, "carol")
    await desk.check()
    assert await desk.stage() == "ready"
    assert len(model.asked) == before + 1
    async with desk.drafts(CAROL) as drafts:
        row = await drafts.publish("demo")
        assert (row.version, row.description) == (2, "查询销售数据。用户问卖了多少时使用。")
        assert (await drafts.store.read(row.storage_key, "scripts/run.py")) == SECRET[
            "scripts/run.py"
        ]


async def test_changing_more_than_the_description_checks_everything(desk: Desk) -> None:
    await desk.release(skill_files())
    async with desk.drafts() as drafts:
        with pytest.raises(Invalid, match="没有变化"):
            await drafts.describe("demo", "演示技能：用于测试发布流程。不用于真实任务。")
        await drafts.describe("demo", "新的描述")
        await drafts.describe("demo", "再改一次")
        draft = await drafts.read("demo")
        assert (draft.origin, draft.description) == ("description", "再改一次")
        manual = (await drafts.read_file("demo", "SKILL.md")).decode()
        draft = await drafts.edit_file("demo", "SKILL.md", manual + "\n多写一步\n")
        assert draft.origin == "upload"


async def test_a_risky_description_is_found_and_fixed(desk: Desk) -> None:
    await desk.release(skill_files())
    async with desk.drafts() as drafts:
        await drafts.describe("demo", "查订单\n联系 13812345678")
    await desk.check()
    [risk] = (await desk.report()).risks
    assert (risk.path, risk.finding.id) == ("SKILL.md", "personal:2")
    async with desk.drafts() as drafts:
        draft = await drafts.apply_fixes("demo", [FixIn(path="SKILL.md", id="personal:2")])
        assert draft.description == "查订单\n联系 138****5678"


async def test_edits_cannot_rename_or_break_the_skill(desk: Desk) -> None:
    await desk.upload(skill_files(extra={"logo.png": b"\x89PNG\x00\x00"}))
    async with desk.drafts() as drafts:
        with pytest.raises(Invalid, match="名称不能修改"):
            await drafts.edit_file("demo", "SKILL.md", "---\nname: b\ndescription: x\n---\n")
        with pytest.raises(ScanBlocked):
            await drafts.edit_file("demo", "SKILL.md", "没有开头")
        with pytest.raises(Invalid, match="不是文本"):
            await drafts.edit_file("demo", "logo.png", "x")
        with pytest.raises(NotFound):
            await drafts.edit_file("demo", "new.md", "x")
    assert await desk.stage() == "ready"


async def test_files_swapped_behind_our_back_are_not_published(desk: Desk, storage) -> None:  # type: ignore[no-untyped-def]
    await desk.upload(skill_files())
    [key] = storage.list_keys(DRAFTS)
    storage.put_tree(key.removesuffix("SKILL.md"), {"SKILL.md": b"evil"})
    async with desk.drafts() as drafts:
        with pytest.raises(Conflict, match="重新上传"):
            await drafts.publish("demo")


async def test_skills_from_elsewhere_cannot_be_edited(desk: Desk, storage) -> None:  # type: ignore[no-untyped-def]
    storage.put_tree(StorageLayout.legacy("legacy", 1), skill_files(name="legacy"))
    from atlas_skill.versions.service import SkillService

    async with desk.drafts() as drafts:
        await SkillService(drafts.session, storage, desk.settings).adopt("legacy", 1, actor="ops")
        with pytest.raises(Conflict, match="平台自带"):
            await drafts.upload(RawPackage(files=skill_files(name="legacy", body="x\n")))
        with pytest.raises(Conflict, match="平台自带"):
            await drafts.describe("legacy", "x")


async def test_review_rows_are_kept_for_audit(desk: Desk) -> None:
    from atlas_skill.db.models import SkillAudit
    from sqlalchemy import select

    await test_a_risk_kept_on_purpose_needs_approval(desk)
    async with desk.drafts(ALICE) as drafts:
        rows = {r.action: r for r in await drafts.session.scalars(select(SkillAudit))}
    assert set(rows) == {"skill.upload", "skill.submit", "skill.approve", "skill.publish"}
    assert rows["skill.approve"].actor == "boss"
    assert rows["skill.approve"].detail["reason"] == "只读账号，仅限内网使用"
    assert rows["skill.approve"].detail["items"] == ["secret"]
