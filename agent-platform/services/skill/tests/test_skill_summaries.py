"""技能列表的摘要：最新一版、待审查的上传、是不是我的。

不连数据库：仓储用假的；目录里建库、清表的夹具在这里换成空的。
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_skill.schemas import SkillSummaryOut
from atlas_skill.versions.service import SkillService


@pytest.fixture(scope="module", autouse=True)
def _test_database() -> Iterator[None]:
    yield


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    yield


def _skill(slug: str, created_by: str) -> Any:
    return SimpleNamespace(uuid=uuid4(), slug=slug, source="tenant", created_by=created_by)


def _version(skill: Any, version: int | None, status: str) -> Any:
    return SimpleNamespace(
        uuid=uuid4(),
        skill_uuid=skill.uuid,
        version=version,
        status=status,
        description=f"{skill.slug} 的说明",
        has_scripts=False,
        published_at=None,
    )


class _Repo:
    def __init__(self, skills: list[Any], versions: list[Any], uploaded: set[UUID]) -> None:
        self._skills, self._versions, self._uploaded = skills, versions, uploaded

    async def skills(self) -> list[Any]:
        return self._skills

    async def latest_released(self) -> list[Any]:
        return [v for v in self._versions if v.version is not None]

    async def pending_uploads(self) -> list[Any]:
        return [v for v in self._versions if v.status == "pending_review"]

    async def skills_uploaded_by(self, user: str) -> set[UUID]:
        return self._uploaded


async def _summaries(repo: _Repo) -> dict[str, SkillSummaryOut]:
    service = SkillService.__new__(SkillService)
    service.repo = repo  # type: ignore[assignment]
    return {s.slug: s for s in await service.summaries("alice")}


async def test_each_skill_shows_its_latest_version_and_pending_upload() -> None:
    old, new, both = _skill("old", "bob"), _skill("new", "bob"), _skill("both", "bob")
    versions = [
        _version(old, 3, "disabled"),
        _version(new, None, "pending_review"),
        _version(both, 2, "published"),
        _version(both, None, "pending_review"),
    ]
    out = await _summaries(_Repo([old, new, both], versions, set()))
    assert out["old"].latest and out["old"].latest.version == 3 and out["old"].pending is None
    assert out["new"].latest is None and out["new"].pending
    assert out["both"].latest and out["both"].latest.status == "published" and out["both"].pending


async def test_mine_is_what_i_created_or_uploaded() -> None:
    created, uploaded, other = _skill("a", "alice"), _skill("b", "bob"), _skill("c", "bob")
    out = await _summaries(_Repo([created, uploaded, other], [], {uploaded.uuid}))
    assert {slug: s.mine for slug, s in out.items()} == {"a": True, "b": True, "c": False}


def test_the_summary_has_no_file_list_or_scan_result() -> None:
    fields = set(SkillSummaryOut.model_json_schema()["$defs"]["SkillVersionSummary"]["properties"])
    assert not fields & {"files", "scan_result", "frontmatter"}
