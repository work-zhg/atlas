from __future__ import annotations

from typing import Annotated, Literal, TypedDict
from uuid import UUID

from atlas_ucclient import Grant, GrantLevel, LevelName, UserInfo, UserType
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from ..access import Level
from .deps import CallerDep, OpenedDep, OwnedDep, WikiDep

__all__ = ["router"]

router = APIRouter(prefix="/v1", tags=["成员"])


type MemberType = Literal["user", "dept"]


class SubjectIn(BaseModel):
    type: MemberType
    id: UUID


class MembersIn(BaseModel):
    subjects: list[SubjectIn] = Field(min_length=1, max_length=50)
    level: GrantLevel


class LevelIn(BaseModel):
    level: GrantLevel


class MemberOut(TypedDict):
    id: str
    type: MemberType
    subject_id: str
    name: str
    account: str | None
    user_type: UserType | None
    level: GrantLevel
    include_sub: bool


class IssueOut(TypedDict):
    uid: UUID
    name: str
    leaving: bool
    error: str | None


class MembersOut(TypedDict):
    items: list[MemberOut]
    issues: list[IssueOut]


class UnlinkedOut(TypedDict):
    username: str
    role: str
    inherited: bool


class InheritedOut(TypedDict):
    uid: UUID
    name: str
    level: LevelName


class GitMembersOut(TypedDict):
    rules_url: str
    unlinked: list[UnlinkedOut]
    inherited: list[InheritedOut]


class PersonOut(TypedDict):
    id: str
    name: str
    account: str
    type: UserType


class DeptOut(TypedDict):
    id: str
    parent_id: str | None
    name: str


@router.get("/projects/{project_id}/members")
async def members(target: OpenedDep, wiki: WikiDep) -> MembersOut:
    """用户中心里的授权，和还没同步到 Git 的人。leaving 是移除了、Git 里还在的。"""
    rows = await wiki.members.members(target.id)
    issues = await wiki.members.issues(target.id) if target.level >= Level.OWNER else []
    return {
        "items": [
            {
                "id": m.grant_id,
                "type": "dept" if m.subject["type"] == "DEPT" else "user",
                "subject_id": m.subject["id"],
                "name": m.subject["name"],
                "account": m.subject.get("account"),
                "user_type": m.subject.get("user_type"),
                "level": m.level,
                "include_sub": m.include_sub,
            }
            for m in rows
        ],
        "issues": [
            {"uid": i.uid, "name": i.name, "leaving": i.leaving, "error": i.error} for i in issues
        ],
    }


@router.post("/projects/{project_id}/members", status_code=204)
async def add_members(target: OwnedDep, body: MembersIn, wiki: WikiDep) -> Response:
    """授权先写用户中心，写成功马上生效，再在后台同步到 Git。部门包括下级部门。"""
    grants = [
        Grant(body.level, s.type, str(s.id), include_sub=s.type == "dept") for s in body.subjects
    ]
    await wiki.members.add(target.id, grants, operator=target.caller.auth_uid)
    target.projects.sync_members(target.project)
    return Response(status_code=204)


@router.patch("/projects/{project_id}/members/{member_id}", status_code=204)
async def change_member(target: OwnedDep, member_id: str, body: LevelIn, wiki: WikiDep) -> Response:
    await wiki.members.change(
        target.id, member_id, Level.of(body.level), operator=target.caller.auth_uid
    )
    target.projects.sync_members(target.project)
    return Response(status_code=204)


@router.delete("/projects/{project_id}/members/{member_id}", status_code=204)
async def remove_member(target: OwnedDep, member_id: str, wiki: WikiDep) -> Response:
    await wiki.members.remove(target.id, member_id, operator=target.caller.auth_uid)
    target.projects.sync_members(target.project)
    return Response(status_code=204)


@router.post("/projects/{project_id}/members/sync", status_code=204)
async def sync_members(target: OwnedDep) -> Response:
    """马上再同步一次 Git，不等自动重试。"""
    target.projects.sync_members(target.project)
    return Response(status_code=204)


@router.get("/projects/{project_id}/members/git")
async def members_in_git(target: OwnedDep, wiki: WikiDep) -> GitMembersOut:
    """仓库里现在的成员，只列要 Owner 留意的，当场去仓库里看。

    unlinked 是对不上企业成员的账号；inherited 是上级群组给的角色比这里的级别高的人，
    他们在本机的权限要到群组里改。rules_url 是改默认分支推送规则的页面。
    """
    found = await wiki.members.in_git(target.id)
    return {
        "rules_url": found.rules_url,
        "unlinked": [
            {"username": m.username, "role": m.role, "inherited": m.inherited}
            for m in found.unlinked
        ],
        "inherited": [
            {"uid": m.uid, "name": m.name, "level": m.level.code} for m in found.inherited
        ],
    }


@router.delete("/projects/{project_id}/members/git/{username}", status_code=204)
async def drop_unlinked(target: OwnedDep, username: str, wiki: WikiDep) -> Response:
    """把一个未关联的账号从仓库里移除。"""
    await wiki.members.drop_unlinked(target.id, username)
    return Response(status_code=204)


def _person(user: UserInfo) -> PersonOut:
    return {
        "id": user["id"],
        "name": user["name"],
        "account": user["account"],
        "type": user["user_type"],
    }


@router.get("/directory/users")
async def search_users(
    c: CallerDep, wiki: WikiDep, q: Annotated[str, Query(min_length=1, max_length=50)]
) -> list[PersonOut]:
    return [_person(u) for u in await wiki.uc.search_users(q)]


@router.get("/directory/depts")
async def depts(c: CallerDep, wiki: WikiDep) -> list[DeptOut]:
    return [
        {"id": d["id"], "parent_id": d["parent_id"], "name": d["name"]}
        for d in await wiki.uc.depts()
    ]
