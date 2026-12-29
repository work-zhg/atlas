from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_tenancy import TenantScope
from atlas_ucclient import Level
from atlas_wiki.access import PushRule
from conftest import Env
from fakes import INSTANCE, TENANT, FakeRepo


def body(repo: FakeRepo, name: str = "交付手册", visibility: str = "public") -> dict[str, Any]:
    ref = {"instance_id": str(INSTANCE), "remote_id": repo.remote_id}
    return {"name": name, "description": "交付流程", "visibility": visibility, "repo": ref}


def handbook(env: Env, **kw: Any) -> FakeRepo:
    files = {"README.md": "# 交付".encode(), "流程/上线.md": "先灰度".encode()}
    members = {UUID(env.wang.uid): Level.WRITE}
    return env.host.company_repo("handbook", UUID(env.lin.uid), files, members=members, **kw)


async def adopt(env: Env, repo: FakeRepo, **kw: Any) -> UUID:
    made = await env.call(env.lin, "POST", "/projects", 202, json=body(repo, **kw))
    await env.settle()
    return UUID(made["id"])


async def test_only_repositories_one_owns_are_offered(env: Env) -> None:
    repo = handbook(env)
    env.host.company_repo("other", UUID(env.wang.uid), {"a.md": b"1"})
    seen = await env.call(env.lin, "GET", "/repo-choices")
    assert [(i["path"], i["used"]) for i in seen["items"]] == [("backend/handbook", False)]
    assert len(seen["notices"]) == 1
    await env.call(env.zhao, "GET", "/repo-choices", 403)
    await env.call(env.wang, "POST", "/projects", 403, json=body(repo))
    hidden = await adopt(env, repo, visibility="private")
    [item] = (await env.call(env.lin, "GET", "/repo-choices"))["items"]
    assert (item["used"], item["used_by"]) == (True, "交付手册")
    env.uc.grants = [g for g in env.uc.grants if g.subject != env.wang.uid]
    env.wiki.access.forget_all()
    repo.members[UUID(env.wang.uid)] = Level.OWNER
    theirs = (await env.call(env.wang, "GET", "/repo-choices", params={"q": "hand"}))["items"]
    assert [(i["used"], i["used_by"]) for i in theirs] == [(True, None)]
    assert (await env.call(env.lin, "POST", "/projects", 409, json=body(repo)))["code"] == (
        "REPO_USED"
    )
    assert hidden in env.host.repos


async def test_members_come_along_and_the_files_stay_as_they_are(env: Env) -> None:
    gone = env.uc.add("离职的", "gone", status="disabled")
    repo = handbook(
        env, from_group={UUID(env.zhao.uid): Level.READ}, unlinked={"ci-bot": "Developer"}
    )
    repo.members[UUID(gone.uid)] = Level.WRITE
    env.host.accounts.add(UUID(gone.uid))
    path = f"/repo-choices/{INSTANCE}/{repo.remote_id}"
    plan = await env.call(env.lin, "GET", path)
    assert [(m["name"], m["level"], m["inherited"]) for m in plan["members"]] == [
        ("王磊", "WRITE", False),
        ("林晓", "OWNER", False),
        ("赵工", "READ", True),
    ]
    assert plan["unlinked"] == [{"username": "ci-bot", "role": "Developer"}]
    project = await adopt(env, repo)
    assert len(repo.commits) == 1
    seen = await env.tree(project)
    assert seen["home"] == "README.md" and seen["edit"]["allowed"] is True
    assert (seen["project"]["adopted"], seen["project"]["removable"]) == (True, False)
    listed = await env.call(env.lin, "GET", f"/projects/{project}/members")
    assert {(m["name"], m["level"]) for m in listed["items"]} == {
        ("林晓", "OWNER"),
        ("王磊", "WRITE"),
        ("赵工", "READ"),
    }
    assert repo.members == {
        UUID(env.lin.uid): Level.OWNER,
        UUID(env.wang.uid): Level.WRITE,
        UUID(env.zhao.uid): Level.READ,
    }
    assert "ci-bot" in repo.unlinked
    with TenantScope.enter(TENANT):
        await env.wiki.updater.run(project)
    found = await env.call(env.wang, "GET", "/search", params={"q": "灰度"})
    assert found["total"] == 1


async def test_a_repo_open_to_every_login_can_only_be_public(env: Env) -> None:
    repo = handbook(env, open_to_all=True)
    said = await env.call(env.lin, "POST", "/projects", 409, json=body(repo, visibility="private"))
    assert said["code"] == "REPO_VISIBLE_TO_ALL"
    project = await adopt(env, repo)
    path, change = f"/projects/{project}", {"visibility": "private"}
    assert (await env.call(env.lin, "PATCH", path, 409, json=change))["code"] == (
        "REPO_VISIBLE_TO_ALL"
    )
    repo.open_to_all = False
    await env.call(env.lin, "PATCH", path, json=change)


async def test_visitors_get_read_on_their_first_pull_and_lose_it_when_private(env: Env) -> None:
    repo = handbook(env)
    project = await adopt(env, repo)
    who = UUID(env.zhao.uid)
    assert who not in repo.members
    await env.call(env.zhao, "GET", f"/projects/{project}/clone")
    assert repo.members[who] is Level.READ
    before = env.host.sets
    await env.call(env.zhao, "GET", f"/projects/{project}/clone")
    await env.call(env.lin, "POST", f"/projects/{project}/members/sync", 204)
    await env.settle()
    assert env.host.sets == before and repo.members[who] is Level.READ
    await env.call(env.lin, "PATCH", f"/projects/{project}", json={"visibility": "private"})
    await env.settle()
    assert who not in repo.members


async def test_people_without_an_account_wait_for_their_first_pull(env: Env) -> None:
    repo = handbook(env)
    project = await adopt(env, repo)
    grant = {"subjects": [{"type": "user", "id": env.zhao.uid}], "level": "WRITE"}
    await env.call(env.lin, "POST", f"/projects/{project}/members", 204, json=grant)
    await env.settle()
    listed = await env.call(env.lin, "GET", f"/projects/{project}/members")
    assert len(listed["items"]) == 3 and listed["issues"] == []
    who = UUID(env.zhao.uid)
    env.host.refuse_accounts = {who}
    said = await env.call(env.zhao, "POST", f"/projects/{project}/checkout", 409)
    assert said["code"] == "GIT_ACCOUNT_MISSING" and "邮箱" in said["message"]
    env.host.refuse_accounts = set()
    await env.call(env.zhao, "POST", f"/projects/{project}/checkout")
    assert repo.members[who] is Level.WRITE


async def test_owners_see_what_git_gives_beyond_the_roster(env: Env) -> None:
    repo = handbook(env, unlinked={"ci-bot": "Developer"})
    project = await adopt(env, repo)
    repo.from_group[UUID(env.zhao.uid)] = Level.OWNER
    path = f"/projects/{project}/members/git"
    await env.call(env.wang, "GET", path, 403)
    seen = await env.call(env.lin, "GET", path)
    assert seen["rules_url"].endswith("/settings/branches")
    assert [(m["name"], m["level"]) for m in seen["inherited"]] == [("赵工", "OWNER")]
    assert [m["username"] for m in seen["unlinked"]] == ["ci-bot"]
    await env.call(env.lin, "DELETE", f"{path}/ci-bot", 204)
    assert (await env.call(env.lin, "GET", path))["unlinked"] == []


async def test_a_protected_branch_closes_editing(env: Env) -> None:
    project = await adopt(env, handbook(env, push_rule=PushRule.OWNER))
    assert (await env.tree(project))["edit"]["allowed"] is True
    assert (await env.tree(project, env.wang))["edit"]["reason"] == "push_rule"


async def test_an_adoption_that_never_finished_can_be_dropped(env: Env) -> None:
    repo = handbook(env)
    env.host.down = True
    project = await adopt(env, repo)
    seen = await env.call(env.lin, "GET", f"/projects/{project}")
    assert (seen["status"], seen["removable"]) == ("creating", True)
    env.host.down = False
    await env.call(env.lin, "DELETE", f"/projects/{project}", 204)
    assert env.uc.objects == {}
    again = await adopt(env, repo)
    assert (await env.tree(again))["project"]["status"] == "ready"
