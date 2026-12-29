from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest
from atlas_tenancy import TenantScope
from atlas_wiki.changes import saving
from atlas_wiki.changes.large import LARGE_BYTES
from atlas_wiki.db.session import get_engine
from conftest import Env

BIG = LARGE_BYTES + 1


async def send(env: Env, project: UUID, action: str, body: dict[str, Any]) -> tuple[int, Any]:
    headers = {"X-Uid": env.lin.uid, "X-Tenant-Id": str(env.lin.tenant)}
    r = await env.http.post(f"/v1/projects/{project}/{action}", headers=headers, json=body)
    return r.status_code, r.json()


async def staged(env: Env, name: str, data: bytes, **kw: Any) -> dict[str, Any]:
    return {"files": [{"id": await env.stage(name, data), "name": name, **kw}]}


def pushes(
    env: Env, project: UUID, times: int, path: str = "本机.md"
) -> list[Callable[[], object]]:
    return [lambda n=n: env.host.push(project, {path: f"第 {n} 次".encode()}) for n in range(times)]


async def test_different_files_uploaded_together_are_all_kept(env: Env) -> None:
    project = await env.project()
    before = len(env.host.repos[project].commits)
    bodies = [await staged(env, f"{n}.md", f"内容 {n}".encode()) for n in range(6)]
    said = await asyncio.gather(*(send(env, project, "files/upload", b) for b in bodies))
    assert [code for code, _ in said] == [200] * 6
    files = env.host.files(project)
    assert {f"{n}.md": files[f"{n}.md"] for n in range(6)} == {
        f"{n}.md": f"内容 {n}".encode() for n in range(6)
    }
    assert len(env.host.repos[project].commits) == before + 6
    assert (await env.tree(project))["commit"] == env.host.repos[project].commits[-1][0].commit_id


async def test_only_the_first_new_version_of_one_file_is_kept(env: Env) -> None:
    project = await env.project(files={"a.md": b"1"})
    seen = await env.blob(project, "a.md")
    bodies = [await staged(env, "a.md", data, expected=seen) for data in (b"2", b"3")]
    said = await asyncio.gather(*(send(env, project, "files/upload", b) for b in bodies))
    assert sorted(code for code, _ in said) == [200, 409]
    [refused] = [body for code, body in said if code == 409]
    assert (refused["code"], refused["details"]) == ("FILE_STALE", {"path": "a.md"})
    assert "a.md" in refused["message"]
    kept = next(i for i, (code, _) in enumerate(said) if code == 200)
    assert env.host.files(project)["a.md"] == (b"2", b"3")[kept]


async def test_only_the_first_of_two_new_files_with_one_name_is_kept(env: Env) -> None:
    project = await env.project()
    bodies = [await staged(env, "a.md", data) for data in (b"2", b"3")]
    said = await asyncio.gather(*(send(env, project, "files/upload", b) for b in bodies))
    assert sorted(code for code, _ in said) == [200, 409]
    assert [body["code"] for code, body in said if code == 409] == ["FILE_EXISTS"]


async def test_two_renames_both_update_the_page_that_links_them(env: Env) -> None:
    project = await env.project(
        files={"a.md": b"A", "b.md": b"B", "目录.md": b"[a](a.md) [b](b.md)"}
    )
    bodies = [
        {"path": f"{n}.md", "expected": await env.blob(project, f"{n}.md"), "name": f"{n}2.md"}
        for n in "ab"
    ]
    said = await asyncio.gather(*(send(env, project, "files/rename", b) for b in bodies))
    assert [code for code, _ in said] == [200, 200]
    files = env.host.files(project)
    assert files["目录.md"] == b"[a](a2.md) [b](b2.md)"
    assert (files["a2.md"], files["b2.md"]) == (b"A", b"B")


async def test_two_large_files_are_both_registered(env: Env) -> None:
    project = await env.project()
    await env.push(project, {".gitattributes": b"*.png filter=lfs diff=lfs merge=lfs -text\n"})
    bodies = [await staged(env, name, name.encode() * BIG) for name in ("a.bin", "b.bin")]
    said = await asyncio.gather(*(send(env, project, "files/upload", b) for b in bodies))
    assert [code for code, _ in said] == [200, 200]
    files = env.host.files(project)
    rules = files[".gitattributes"].decode()
    assert "/a.bin filter=lfs" in rules and "/b.bin filter=lfs" in rules
    assert all(files[n].startswith(b"version https://git-lfs") for n in ("a.bin", "b.bin"))


async def test_a_push_in_between_is_kept_and_the_upload_still_lands(env: Env) -> None:
    project = await env.project()
    env.host.meanwhile = pushes(env, project, saving.TRIES - 1)
    code, _ = await send(env, project, "files/upload", await staged(env, "a.md", b"1"))
    assert code == 200
    files = env.host.files(project)
    assert (files["a.md"], files["本机.md"]) == (b"1", "第 1 次".encode())


async def test_a_push_to_the_same_file_is_never_overwritten(env: Env) -> None:
    project = await env.project(files={"a.md": b"1"})
    seen = await env.blob(project, "a.md")
    env.host.meanwhile = pushes(env, project, 1, "a.md")
    body = await staged(env, "a.md", b"2", expected=seen)
    code, said = await send(env, project, "files/upload", body)
    assert (code, said["code"], said["details"]["path"]) == (409, "FILE_STALE", "a.md")
    assert env.host.files(project)["a.md"] == "第 0 次".encode()


async def test_a_large_file_is_registered_again_when_the_rules_changed(env: Env) -> None:
    project = await env.project()
    rule = b"*.svg filter=lfs diff=lfs merge=lfs -text\n"
    env.host.meanwhile = [lambda: env.host.push(project, {".gitattributes": rule})]
    code, _ = await send(env, project, "files/upload", await staged(env, "图.svg", b"<svg/>"))
    assert code == 200
    assert env.host.files(project)["图.svg"].startswith(b"version https://git-lfs")
    assert env.host.files(project)[".gitattributes"] == rule


async def test_a_busy_project_says_so_and_keeps_the_upload(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = await env.project()
    body = await staged(env, "a.md", b"1")
    env.host.meanwhile = pushes(env, project, saving.TRIES)
    code, said = await send(env, project, "files/upload", body)
    assert (code, said["code"]) == (409, "PROJECT_BUSY")
    assert "a.md" not in env.host.files(project)

    monkeypatch.setattr(saving, "WAIT_S", 0.05)
    with TenantScope.enter(env.lin.tenant):
        async with env.wiki.locks.hold("save", project):
            code, said = await send(env, project, "files/upload", body)
    assert (code, said["code"]) == (409, "PROJECT_BUSY")

    code, _ = await send(env, project, "files/upload", body)
    assert code == 200 and env.host.files(project)["a.md"] == b"1"


async def test_waiting_in_the_queue_holds_no_database_connection(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = await env.project()
    body = await staged(env, "a.md", b"1")
    asked = asyncio.Event()
    hold = env.wiki.locks.hold

    def seen(*parts: Any, **kw: Any) -> Any:
        if parts == ("save", project):
            asked.set()
        return hold(*parts, **kw)

    with TenantScope.enter(env.lin.tenant):
        async with hold("save", project):
            monkeypatch.setattr(env.wiki.locks, "hold", seen)
            waiting = asyncio.create_task(send(env, project, "files/upload", body))
            await asked.wait()
            pool: Any = get_engine().pool
            held = pool.checkedout()
    assert (await waiting)[0] == 200
    assert held == 0


async def test_projects_do_not_wait_for_each_other(env: Env) -> None:
    one, other = await env.project("一"), await env.project("二")
    with TenantScope.enter(env.lin.tenant):
        async with env.wiki.locks.hold("save", one):
            code, _ = await send(env, other, "files/upload", await staged(env, "a.md", b"1"))
    assert code == 200


async def test_nothing_is_saved_from_an_old_directory_when_git_is_down(env: Env) -> None:
    project = await env.project(files={"a.md": b"1"})
    body = await staged(env, "b.md", b"2")
    await env.tree(project)
    env.host.down = True
    code, said = await send(env, project, "files/upload", body)
    assert (code, said["code"]) == (503, "GIT_UNAVAILABLE")
