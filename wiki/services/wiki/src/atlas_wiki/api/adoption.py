from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_ucclient import LevelName
from fastapi import APIRouter, Query

from ..access import PushRule
from ..projects import AdoptionPreview, Choice
from ..repo import RepoRef
from .deps import CallerDep, SessionDep, WikiDep

__all__ = ["router"]

router = APIRouter(prefix="/v1", tags=["已有仓库"])


class RepoChoiceOut(TypedDict):
    instance_id: UUID
    instance_name: str
    remote_id: str
    path: str
    name: str
    description: str
    open_to_all: bool
    used: bool
    used_by: str | None


class RepoChoicesOut(TypedDict):
    items: list[RepoChoiceOut]
    has_more: bool
    notices: list[str]


class NewcomerOut(TypedDict):
    uid: str
    name: str
    digital: bool
    level: LevelName
    inherited: bool


class UnlinkedAccountOut(TypedDict):
    username: str
    role: str


class RepoPreviewOut(TypedDict):
    path: str
    name: str
    open_to_all: bool
    push_rule: PushRule
    used: bool
    too_many_files: bool
    members: list[NewcomerOut]
    unlinked: list[UnlinkedAccountOut]


def _choice(c: Choice) -> RepoChoiceOut:
    return {
        "instance_id": c.repo.ref.instance_id,
        "instance_name": c.repo.instance_name,
        "remote_id": c.repo.ref.remote_id,
        "path": c.repo.path,
        "name": c.repo.name,
        "description": c.repo.description,
        "open_to_all": c.repo.open_to_all,
        "used": c.repo.used,
        "used_by": c.used_by,
    }


def _preview(p: AdoptionPreview) -> RepoPreviewOut:
    return {
        "path": p.plan.path,
        "name": p.plan.name,
        "open_to_all": p.plan.open_to_all,
        "push_rule": p.plan.push_rule,
        "used": p.plan.used,
        "too_many_files": p.plan.too_many_files,
        "members": [
            {
                "uid": m.uid,
                "name": m.name,
                "digital": m.digital,
                "level": m.level.code,
                "inherited": m.inherited,
            }
            for m in p.members
        ],
        "unlinked": [{"username": m.username, "role": m.role} for m in p.unlinked],
    }


@router.get("/repo-choices")
async def repo_choices(
    c: CallerDep,
    wiki: WikiDep,
    session: SessionDep,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> RepoChoicesOut:
    """企业已经接入的代码仓库里，本人是 Owner 的仓库。

    used 是已经被使用，不能再选；used_by 是用它的项目，看不到那个项目时为空。
    notices 是哪些代码仓库没列出来、为什么。
    """
    found = await wiki.projects(session).adoption.choices(c, q.strip(), page)
    return {
        "items": [_choice(x) for x in found.items],
        "has_more": found.more,
        "notices": found.notices,
    }


@router.get("/repo-choices/{instance_id}/{remote_id}")
async def preview_repo(
    instance_id: UUID, remote_id: str, c: CallerDep, wiki: WikiDep, session: SessionDep
) -> RepoPreviewOut:
    """使用一个已有的仓库之前看一眼：会导入哪些成员，哪些账号对不上企业成员、不导入。"""
    ref = RepoRef(instance_id, remote_id)
    return _preview(await wiki.projects(session).adoption.preview(c, ref))
