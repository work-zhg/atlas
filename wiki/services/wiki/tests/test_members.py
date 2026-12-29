from __future__ import annotations

from uuid import UUID

import httpx
from atlas_jobs import JobContext, NoParams
from atlas_opsapi import sign
from atlas_ucclient import Level
from atlas_wiki.access import PushRule
from atlas_wiki.members import PollRostersJob, RetryFailedJob
from conftest import OPS_KEY, Env
from fakes import OTHER_TENANT

CTX = JobContext.__new__(JobContext)


async def test_granting_a_department_reaches_everyone_in_it(env: Env) -> None:
    project = await env.project()
    dept = env.uc.dept("客服部")
    env.wang.dept = env.zhao.dept = dept
    body = {"subjects": [{"type": "dept", "id": dept}], "level": "WRITE"}
    await env.call(env.lin, "POST", f"/projects/{project}/members", 204, json=body)
    assert (await env.tree(project, env.wang))["edit"]["allowed"] is True
    await env.settle()
    assert env.host.repos[project].members == {
        UUID(env.lin.uid): Level.OWNER,
        UUID(env.wang.uid): Level.WRITE,
        UUID(env.zhao.uid): Level.WRITE,
    }
    seen = await env.call(env.lin, "GET", f"/projects/{project}/members")
    assert [(m["name"], m["type"], m["level"]) for m in seen["items"]] == [
        ("林晓", "user", "OWNER"),
        ("客服部", "dept", "WRITE"),
    ]
    assert seen["issues"] == []


async def test_only_owners_manage_and_one_owner_stays(env: Env) -> None:
    project = await env.project()
    body = {"subjects": [{"type": "user", "id": env.zhao.uid}], "level": "READ"}
    await env.call(env.wang, "POST", f"/projects/{project}/members", 403, json=body)
    [me] = (await env.call(env.lin, "GET", f"/projects/{project}/members"))["items"]
    path = f"/projects/{project}/members/{me['id']}"
    assert (await env.call(env.lin, "DELETE", path, 409))["code"] == "LAST_OWNER"
    await env.call(env.lin, "PATCH", path, 409, json={"level": "READ"})
    other = await env.project("别的")
    [theirs] = (await env.call(env.lin, "GET", f"/projects/{other}/members"))["items"]
    foreign = f"/projects/{project}/members/{theirs['id']}"
    await env.call(env.lin, "DELETE", foreign, 404)


async def test_a_failed_removal_stays_listed_until_git_accepts_it(env: Env) -> None:
    project = await env.project()
    who = UUID(env.wang.uid)
    body = {"subjects": [{"type": "user", "id": env.wang.uid}], "level": "WRITE"}
    await env.call(env.lin, "POST", f"/projects/{project}/members", 204, json=body)
    await env.settle()
    env.host.refuse_members = {who}
    member = (await env.call(env.lin, "GET", f"/projects/{project}/members"))["items"][1]
    await env.call(env.lin, "DELETE", f"/projects/{project}/members/{member['id']}", 204)
    await env.settle()
    seen = await env.call(env.lin, "GET", f"/projects/{project}/members")
    assert [(i["name"], i["leaving"]) for i in seen["issues"]] == [("王磊", True)]
    assert len(seen["items"]) == 1
    env.host.refuse_members = set()
    await env.call(env.lin, "POST", f"/projects/{project}/members/sync", 204)
    await env.settle()
    assert who not in env.host.repos[project].members
    assert (await env.call(env.lin, "GET", f"/projects/{project}/members"))["issues"] == []


async def test_changes_made_in_the_user_center_and_in_git_are_followed(env: Env) -> None:
    project = await env.project()
    repo, who = env.host.repos[project], UUID(env.wang.uid)
    wiki = env.wiki
    env.uc.give(str(project), "WRITE", env.wang)
    async with wiki.sessions() as session:
        from atlas_tenancy import SystemReason, TenantScope
        from atlas_wiki.members import RoleSync
        from sqlalchemy import update

        with TenantScope.system(SystemReason.SWEEP):
            await session.execute(update(RoleSync).values(compared_at=None, checked_at=None))
            await session.commit()
    await PollRostersJob(wiki.sessions, wiki.uc, wiki.syncer).execute(CTX, NoParams())
    assert repo.members[who] is Level.WRITE
    stranger = UUID(env.zhao.uid)
    repo.members[who] = Level.OWNER
    repo.members[stranger] = Level.WRITE
    repo.push_rule = PushRule.OWNER
    await wiki.check_git().execute(CTX, NoParams())
    seen = await env.call(env.wang, "GET", f"/projects/{project}/tree")
    assert seen["edit"]["reason"] == "push_rule"
    assert repo.members[who] is Level.WRITE
    assert stranger not in repo.members
    await RetryFailedJob(wiki.sessions, wiki.syncer).execute(CTX, NoParams())


async def test_a_public_project_does_not_list_the_whole_company(env: Env) -> None:
    project = await env.project()
    repo = env.host.repos[project]
    env.host.staff = {UUID(p.uid) for p in (env.lin, env.wang, env.zhao)}
    path = f"/projects/{project}/members/git"
    assert len(env.host._everyone_in(repo)) == 4
    seen = await env.call(env.lin, "GET", path)
    assert (seen["inherited"], seen["unlinked"]) == ([], [])
    repo.from_group[UUID(env.zhao.uid)] = Level.WRITE
    repo.unlinked["ci-bot"] = "write"
    seen = await env.call(env.lin, "GET", path)
    assert [(m["name"], m["level"]) for m in seen["inherited"]] == [("赵工", "WRITE")]
    assert [m["username"] for m in seen["unlinked"]] == ["ci-bot"]


async def test_making_a_project_private_takes_it_back_from_everyone(env: Env) -> None:
    project = await env.project()
    assert env.host.repos[project].everyone is True
    await env.call(env.lin, "PATCH", f"/projects/{project}", json={"visibility": "private"})
    await env.settle()
    assert env.host.repos[project].everyone is False
    await env.call(env.wang, "GET", f"/projects/{project}/tree", 404)


THREAD = "01a30000-0000-7000-8000-000000000001"


async def test_closing_a_company_removes_only_its_own(env: Env) -> None:
    import mock_pg

    other = env.uc.add("张伟", "zhangwei", tenant=OTHER_TENANT)
    gone = await env.project(files={"a.md": b"1"})
    kept = await env.project("别家的", {"b.md": b"1"}, who=other)
    for person, project in ((env.lin, gone), (other, kept)):
        headers = {"X-Uid": person.uid, "X-Tenant-Id": str(person.tenant), "X-Thread-Id": THREAD}
        await env.http.post(f"/v1/projects/{project}/checkout", headers=headers)
        env.host.push(project, {"c.md": b"1"}, message=f"改\n\nConversation: {THREAD}\n")
        assert (await env.call(person, "GET", f"/conversations/{THREAD}/changes"))["changes"]
    path = f"/ops/v1/tenants/{env.lin.tenant}"
    r = await ops(env.http, "DELETE", path)
    assert r.status_code == 200, r.text
    assert r.json()["remaining"] is False
    for table in (
        "wk_project",
        "wk_document",
        "wk_index",
        "wk_role_sync",
        "wk_synced_member",
        "wk_conversation_project",
        "wk_conversation_change",
    ):
        rows = mock_pg.table(table, "atlas_wiki_test")
        assert {row["project_uuid"] for row in rows} == {kept}, table
    assert {k.split("/")[0] for k in env.store.objects} == {str(OTHER_TENANT)}
    assert gone != kept


async def ops(http: httpx.AsyncClient, method: str, path: str) -> httpx.Response:
    return await http.request(method, path, headers=sign(OPS_KEY.encode(), method, path))
