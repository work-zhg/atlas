from __future__ import annotations

from typing import Any
from uuid import UUID

from conftest import Env
from fakes import Person

THREAD = "01a30000-0000-7000-8000-000000000001"
OTHER = "01a30000-0000-7000-8000-000000000002"
EXPORT = "# 订单导出\n\n- 单次最多导出 **5** 万行\n- 文件保留 7 天\n".encode()


async def prepare(env: Env, project: UUID, thread: str = THREAD) -> None:
    headers = {"X-Uid": env.lin.uid, "X-Tenant-Id": str(env.lin.tenant), "X-Thread-Id": thread}
    r = await env.http.post(f"/v1/projects/{project}/checkout", headers=headers)
    assert r.status_code == 200, r.text


async def save(
    env: Env, project: UUID, files: dict[str, bytes | None], title: str, thread: str = THREAD
) -> str:
    message = f"{title}\n\nEdited-By: 通用助手\nConversation: {thread}\n"
    return env.host.push(project, files, message=message, author="林晓")


async def changes(env: Env, thread: str = THREAD, who: Person | None = None) -> dict[str, Any]:
    return await env.call(who or env.lin, "GET", f"/conversations/{thread}/changes")


async def undo(env: Env, project: UUID, commit: str) -> str:
    done = await env.call(env.lin, "POST", f"/projects/{project}/commits/{commit}/revert")
    return done["commit"]


async def test_a_conversation_lists_only_what_it_changed(env: Env) -> None:
    project = await env.project(
        files={"产品/导出.md": EXPORT, "表.csv": "城,限\n北京,1\n".encode()}
    )
    assert await changes(env) == {"projects": [], "changes": [], "hidden": []}
    await prepare(env, project)
    mine = await save(
        env,
        project,
        {"产品/导出.md": EXPORT.replace(b"**5**", b"**10**"), "表.csv": "城,限\n北京,2\n".encode()},
        "将导出上限改为 10 万行",
    )
    await save(env, project, {"别的.md": b"x"}, "另一段对话改的", OTHER)
    for n in range(4):
        env.host.push(project, {"本机.md": str(n).encode()})
    seen = await changes(env)
    assert seen["projects"] == [{"id": str(project), "name": "订单后台", "editable": True}]
    [change] = seen["changes"]
    assert (change["commit"], change["title"], change["author"], change["edited_by"]) == (
        mine,
        "将导出上限改为 10 万行",
        "林晓",
        "通用助手",
    )
    by_path = {f["path"]: f for f in change["files"]}
    text = by_path["产品/导出.md"]
    assert (text["added"], text["removed"], text["change"], text["label"]) == (
        1,
        1,
        "modified",
        None,
    )
    assert [(p["op"], p["text"]) for p in text["sample"]] == [
        (" ", "单次最多导出 "),
        ("-", "5"),
        ("+", "10"),
        (" ", " 万行"),
    ]
    sheet = by_path["表.csv"]
    assert (sheet["label"], [p["text"] for p in sheet["sample"]]) == ("B2", ["1", "2"])


async def test_undo_and_restore_show_on_the_original_change(env: Env) -> None:
    project = await env.project(files={"导出.md": EXPORT})
    await prepare(env, project)
    mine = await save(env, project, {"导出.md": EXPORT.replace(b"7", b"30")}, "改保留天数")
    assert (await changes(env))["changes"][0]["undone_by"] is None
    path = f"/projects/{project}/commits/{mine}/standing"
    back = await undo(env, project, mine)
    assert (await changes(env))["changes"][0]["undone_by"] == back
    assert (await env.call(env.lin, "GET", path))["undone_by"] == back
    again = await undo(env, project, back)
    assert (await changes(env))["changes"][0]["undone_by"] is None
    assert (await env.call(env.lin, "GET", path))["undone_by"] is None
    third = await undo(env, project, again)
    [change] = (await changes(env))["changes"]
    assert change["undone_by"] == third
    assert (await env.call(env.lin, "GET", path))["undone_by"] == third


async def test_nothing_seen_is_missed_when_everything_is_read_at_once(env: Env) -> None:
    project = await env.project(files={"导出.md": EXPORT})
    await prepare(env, project)
    first = await save(env, project, {"导出.md": EXPORT.replace(b"7", b"30")}, "一")
    back = await undo(env, project, first)
    await prepare(env, project)
    second = await save(env, project, {"新.md": b"# T\n\nhello"}, "二")
    found = (await changes(env))["changes"]
    assert [(c["commit"], c["undone_by"]) for c in found] == [(first, back), (second, None)]
    [added] = found[1]["files"]
    assert (added["change"], added["added"]) == ("added", 3)
    assert added["sample"] == [{"op": "+", "text": "hello"}]


async def test_projects_the_reader_cannot_see_give_away_nothing(env: Env) -> None:
    project = await env.project("薪酬制度", {"a.md": b"1"}, visibility="private")
    await prepare(env, project)
    await save(env, project, {"a.md": b"2"}, "改薪酬")
    seen = await changes(env, who=env.wang)
    assert (seen["projects"], seen["changes"], len(seen["hidden"])) == ([], [], 1)


async def test_git_down_still_shows_what_is_already_known(env: Env) -> None:
    project = await env.project(files={"a.md": b"1"})
    await prepare(env, project)
    await save(env, project, {"a.md": b"2"}, "改")
    assert len((await changes(env))["changes"]) == 1
    env.host.down = True
    assert len((await changes(env))["changes"]) == 1


async def test_removing_a_project_forgets_its_conversations(env: Env) -> None:
    project = await env.project(files={"a.md": b"1"})
    await prepare(env, project)
    await save(env, project, {"a.md": b"2"}, "改")
    assert (await changes(env))["changes"]
    env.host.repos[project].gone = True
    await env.call(env.lin, "GET", f"/projects/{project}/tree", 409)
    await env.call(env.lin, "DELETE", f"/projects/{project}", 204)
    assert await changes(env) == {"projects": [], "changes": [], "hidden": []}
