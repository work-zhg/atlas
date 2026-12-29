from __future__ import annotations

import re

from atlas_wiki.settings import WikiSettings
from conftest import Env


async def test_create_makes_repo_first_commit_and_syncs(env: Env) -> None:
    project = await env.project("订单后台")
    repo = env.host.repos[project]
    assert repo.name == "dingdan-houtai"
    assert set(repo.commits[0][1]) == {"首页.md", ".gitattributes"}
    assert repo.commits[0][0].author.name == "林晓"
    assert repo.everyone is True
    seen = await env.tree(project)
    assert seen["project"]["status"] == "ready"
    assert seen["project"]["level"] == "OWNER"
    assert seen["home"] == "首页.md"
    assert [f["path"] for f in seen["files"]] == ["首页.md"]
    assert seen["edit"] == {"allowed": True, "reason": None, "message": None}


async def test_create_resumes_where_it_stopped(env: Env) -> None:
    env.host.down = True
    body = {"name": "客服话术"}
    made = await env.call(env.lin, "POST", "/projects", 202, json=body)
    await env.settle()
    seen = await env.call(env.lin, "GET", f"/projects/{made['id']}")
    assert (seen["status"], seen["error"]) == ("creating", "Git 服务连接失败，请稍后重试")
    await env.call(env.wang, "GET", f"/projects/{made['id']}", 404)
    env.host.down = False
    await env.call(env.lin, "POST", f"/projects/{made['id']}/retry", 202)
    await env.settle()
    assert (await env.call(env.lin, "GET", f"/projects/{made['id']}"))["status"] == "ready"
    assert len(env.uc.grants) == 1


async def test_an_english_user_gets_english(env: Env) -> None:
    env.lin.locale = "en-US"
    project = await env.project("Orders")
    commit = env.host.repos[project].commits[0]
    assert commit[0].message == "New project: Orders"
    assert set(commit[1]) == {"Home.md", ".gitattributes"}
    assert (await env.tree(project))["home"] == "Home.md"
    files = [{"id": await env.stage("a.md", b"1"), "name": "a.md"}]
    await env.call(env.lin, "POST", f"/projects/{project}/files/upload", json={"files": files})
    assert env.host.repos[project].commits[-1][0].message.startswith("Upload: a.md")


async def test_a_saved_failure_is_shown_in_the_language_of_the_reader(env: Env) -> None:
    env.host.down = True
    made = await env.call(env.lin, "POST", "/projects", 202, json={"name": "客服话术"})
    await env.settle()
    env.lin.locale = "en-US"
    seen = await env.call(env.lin, "GET", f"/projects/{made['id']}")
    assert seen["error"] == "Could not connect to the Git service. Try again later"


def test_user_center_accepts_the_operation_code() -> None:
    code = WikiSettings.model_fields["create_operation"].default
    assert re.fullmatch(r"[a-z][a-z0-9_]*:[a-z][a-z0-9_]*", code)


async def test_who_can_create(env: Env) -> None:
    await env.call(env.zhao, "POST", "/projects", 403, json={"name": "x"})
    assert (await env.call(env.zhao, "GET", "/me"))["can_create"] is False


async def test_public_is_seen_by_all_private_only_by_members(env: Env) -> None:
    shown = await env.project("订单后台")
    hidden = await env.project("薪酬制度", visibility="private")
    assert (await env.tree(shown, env.wang))["edit"]["reason"] == "read_only"
    await env.call(env.wang, "GET", f"/projects/{hidden}/tree", 404)
    listed = await env.call(env.wang, "GET", "/projects")
    assert [p["name"] for p in listed["items"]] == ["订单后台"]
    assert listed["total"] == 1
    env.uc.give(str(hidden), "READ", env.wang)
    env.wiki.access.forget_all()
    assert (await env.tree(hidden, env.wang))["project"]["level"] == "READ"
    mine = await env.call(env.wang, "GET", "/projects", params={"scope": "mine"})
    assert [p["name"] for p in mine["items"]] == ["薪酬制度"]
    counts = await env.call(env.wang, "GET", "/projects/counts")
    assert counts == {"all": 2, "mine": 1, "archived": 0}


async def test_listing_some_projects_and_what_an_agent_shares(env: Env) -> None:
    shown = await env.project("订单后台")
    hidden = await env.project("薪酬制度", visibility="private")
    robot = env.uc.add("数据助手", "robot", kind="digital")
    env.uc.give(str(shown), "READ", robot)

    async def listed(**params: str) -> list[tuple[str, bool]]:
        found = await env.call(env.lin, "GET", "/projects", params=params)
        return [(p["name"], p["editable"]) for p in found["items"]]

    assert await listed() == [("薪酬制度", True), ("订单后台", True)]
    assert await listed(ids=str(hidden)) == [("薪酬制度", True)]
    assert await listed(agent_uid=robot.uid) == [("订单后台", False)]


async def test_one_company_never_sees_another(env: Env) -> None:
    from fakes import OTHER_TENANT

    project = await env.project("订单后台", {"a.md": "导出上限".encode()})
    other = env.uc.add("张伟", "zhangwei", tenant=OTHER_TENANT)
    assert (await env.call(other, "GET", "/projects"))["total"] == 0
    await env.call(other, "GET", f"/projects/{project}/tree", 404)
    assert (await env.call(other, "GET", "/search", params={"q": "导出"}))["total"] == 0


async def test_a_commit_of_a_private_project_does_not_open_through_a_public_one(env: Env) -> None:
    shown = await env.project("公开的")
    hidden = await env.project("私有的", {"密.md": b"1"}, visibility="private")
    commit = (await env.tree(hidden))["commit"]
    params = {"path": "密.md", "commit": commit}
    await env.call(env.wang, "GET", f"/projects/{shown}/preview", 404, params=params)


async def test_archive_and_restore(env: Env) -> None:
    project = await env.project("订单后台", {"a.md": "导出上限".encode()})
    await env.call(env.wang, "POST", f"/projects/{project}/archive", 403, json={"archived": True})
    await env.call(env.lin, "POST", f"/projects/{project}/archive", json={"archived": True})
    assert (await env.call(env.lin, "GET", "/projects"))["total"] == 0
    old = await env.call(env.lin, "GET", "/projects", params={"scope": "archived"})
    assert old["total"] == 1
    assert (await env.tree(project))["edit"]["reason"] == "archived"
    assert (await env.call(env.lin, "GET", "/search", params={"q": "导出"}))["total"] == 0
    await env.call(env.lin, "POST", f"/projects/{project}/archive", json={"archived": False})
    assert (await env.tree(project))["edit"]["allowed"] is True


async def test_git_down_shows_the_last_content_and_closes_editing(env: Env) -> None:
    project = await env.project("订单后台", {"a.md": b"# a"})
    before = await env.tree(project)
    await env.call(env.lin, "GET", f"/projects/{project}/preview", params={"path": "a.md"})
    env.host.down = True
    seen = await env.tree(project)
    assert (seen["stale"], seen["commit"]) == (True, before["commit"])
    assert seen["edit"]["reason"] == "git_down"
    found = await env.call(env.lin, "GET", f"/projects/{project}/preview", params={"path": "a.md"})
    assert found["text"] == "# a"


async def test_missing_repo_can_be_removed_by_the_owner_only_then(env: Env) -> None:
    project = await env.project("订单后台")
    await env.call(env.lin, "DELETE", f"/projects/{project}", 409)
    env.host.repos[project].gone = True
    await env.call(env.lin, "GET", f"/projects/{project}/tree", 409)
    assert (await env.call(env.lin, "GET", f"/projects/{project}"))["status"] == "missing"
    await env.call(env.lin, "DELETE", f"/projects/{project}", 204)
    await env.call(env.lin, "GET", f"/projects/{project}", 404)
    assert env.uc.objects == {}


async def test_rename_project_and_checkout(env: Env) -> None:
    project = await env.project("订单后台")
    await env.call(env.lin, "PATCH", f"/projects/{project}", json={"name": " 订单  中心 "})
    assert env.uc.objects[str(project)][0] == "订单 中心"
    at = await env.call(env.lin, "POST", f"/projects/{project}/checkout")
    assert at["clone_url"] == "https://git.example.test/xinghe/dingdan-houtai.git"
    assert at["signature"] == {
        "author_name": env.lin.name,
        "author_email": f"{env.lin.uid}@users.atlas.internal",
        "edited_by": None,
    }
    robot = env.uc.add("数据助手", "robot", kind="digital")
    env.uc.give(str(project), "WRITE", robot)
    acting = {"X-Uid": env.wang.uid, "X-Auth-Uid": robot.uid, "X-Tenant-Id": str(robot.tenant)}
    asked = await env.http.post(f"/v1/projects/{project}/checkout", headers=acting)
    assert asked.json()["signature"] == {
        "author_name": env.wang.name,
        "author_email": f"{env.wang.uid}@users.atlas.internal",
        "edited_by": "数据助手",
    }
    said = await env.call(env.wang, "POST", f"/projects/{project}/checkout", 409)
    assert said["details"]["reason"] == "read_only"
    assert (await env.call(env.wang, "GET", f"/projects/{project}/clone"))["branch"] == "main"
