from __future__ import annotations

from atlas_skill.access.control import Principal
from atlas_skill.db.session import get_sessionmaker
from atlas_skill.drafts.board import SkillBoard
from atlas_skill.schemas import SkillSummaryOut
from skill_testkit import ALICE, BOSS, CAROL, Desk, skill_files

SECRET = {"a.py": b'TOKEN = "demo_abcdef123"\n'}
NOBODY = Principal("dave")


async def _skills(desk: Desk, who: Principal) -> dict[str, SkillSummaryOut]:
    async with get_sessionmaker()() as s:
        return {x.slug: x for x in await SkillBoard(s, desk.storage, who).skills()}


async def test_the_owner_sees_where_the_draft_stands(desk: Desk) -> None:
    await desk.release(skill_files())
    await desk.upload(skill_files(extra=SECRET))
    await desk.upload(skill_files(name="fresh"))
    mine = await _skills(desk, ALICE)
    draft = mine["demo"].draft
    assert draft and (draft.stage, draft.risks, draft.risk_count) == ("risky", ["secret"], 1)
    assert mine["demo"].latest and mine["demo"].latest.version == 1
    fresh = mine["fresh"]
    assert fresh.latest is None and fresh.draft and fresh.draft.stage == "ready"
    assert fresh.mine and fresh.editable


async def test_others_only_learn_that_someone_is_editing(desk: Desk) -> None:
    await desk.release(skill_files())
    await desk.upload(skill_files(extra=SECRET))
    await desk.upload(skill_files(name="fresh"))
    theirs = await _skills(desk, CAROL)
    assert set(theirs) == {"demo"}
    draft = theirs["demo"].draft
    assert draft and (draft.by, draft.mine, draft.stage, draft.risks) == ("alice", False, None, [])
    everyone = await _skills(desk, NOBODY)
    assert set(everyone) == {"demo"} and everyone["demo"].draft is None
    assert not everyone["demo"].editable
    assert set(await _skills(desk, BOSS)) == {"demo", "fresh"}


async def test_managers_see_what_waits_for_approval(desk: Desk) -> None:
    await desk.upload(skill_files(extra=SECRET))
    async with desk.drafts() as drafts:
        await drafts.submit("demo", "内网使用")
    draft = (await _skills(desk, BOSS))["demo"].draft
    assert draft and (draft.stage, draft.reason, draft.risks) == (
        "in_review",
        "内网使用",
        ["secret"],
    )


async def test_description_source_follows_the_reader(desk: Desk) -> None:
    await desk.release(skill_files(extra={"references/a.md": b"ref"}))
    async with desk.drafts() as drafts:
        await drafts.describe("demo", "草稿里的描述")

    async def source(who: Principal) -> tuple[str, bool, bool]:
        async with get_sessionmaker()() as s:
            out = await SkillBoard(s, desk.storage, who).description_source("demo")
            assert out.files == ["references/a.md"]
            assert out.manual == "# Demo\n\n按步骤做事。"
            return out.description, out.draft, out.editable

    assert await source(ALICE) == ("草稿里的描述", True, True)
    published = "演示技能：用于测试发布流程。不用于真实任务。"
    assert await source(CAROL) == (published, False, False)
    assert await source(NOBODY) == (published, False, False)
