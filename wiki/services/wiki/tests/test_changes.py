from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from atlas_wiki.changes.large import LargeRules
from conftest import Env

EXPORT = "# 订单导出\n\n单次最多导出 5 万行\n\n文件保留 7 天\n".encode()


async def upload(env: Env, project: UUID, name: str, data: bytes, **kw: Any) -> dict[str, Any]:
    staged = await env.stage(name, data)
    body = {"folder": kw.pop("folder", ""), "files": [{"id": staged, "name": name, **kw}]}
    return await env.call(env.lin, "POST", f"/projects/{project}/files/upload", json=body)


async def history(env: Env, project: UUID, **params: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while True:
        page = await env.call(env.lin, "GET", f"/projects/{project}/history", params=params)
        out += page["items"]
        if page["next"] is None:
            return out
        params = {"cursor": page["next"]}


async def revert(env: Env, project: UUID, commit: str, expect: int = 200) -> dict[str, Any]:
    return await env.call(env.lin, "POST", f"/projects/{project}/commits/{commit}/revert", expect)


async def test_upload_is_one_commit_and_leaves_no_temporary_files(env: Env) -> None:
    project = await env.project()
    ids = [await env.stage("a.md", b"# A"), await env.stage("图.png", b"\x89PNG" * 10)]
    files = [{"id": ids[0], "name": "a.md"}, {"id": ids[1], "name": "图.png"}]
    await env.call(
        env.lin,
        "POST",
        f"/projects/{project}/files/upload",
        json={"folder": "资料/", "files": files},
    )
    seen = {f["path"]: f["size"] for f in (await env.tree(project))["files"]}
    assert seen == {
        "首页.md": len(env.host.files(project)["首页.md"]),
        "资料/a.md": 3,
        "资料/图.png": 40,
    }
    assert env.host.files(project)["资料/图.png"].startswith(b"version https://git-lfs")
    assert not [k for k in env.store.objects if "/staged/" in k]
    [newest, first] = await history(env, project)
    assert (newest["title"], newest["author"], newest["local"]) == ("上传 2 个文件", "林晓", False)
    assert first["title"] == "新建项目「订单后台」"


async def test_upload_never_overwrites_unseen_content(env: Env) -> None:
    project = await env.project(files={"a.md": b"1"})
    staged = await env.stage("a.md", b"2")
    body: dict[str, Any] = {"files": [{"id": staged, "name": "a.md"}]}
    await env.call(env.lin, "POST", f"/projects/{project}/files/upload", 409, json=body)
    body["files"][0]["expected"] = await env.blob(project, "a.md")
    await env.push(project, {"a.md": b"3"})
    await env.call(env.lin, "POST", f"/projects/{project}/files/upload", 409, json=body)
    body["files"][0]["expected"] = await env.blob(project, "a.md")
    await env.call(env.lin, "POST", f"/projects/{project}/files/upload", json=body)
    assert env.host.files(project)["a.md"] == b"2"


async def test_only_writers_change_and_only_their_own_uploads(env: Env) -> None:
    project = await env.project(files={"a.md": b"1"})
    staged = await env.stage("b.md", b"2")
    body = {"files": [{"id": staged, "name": "b.md"}]}
    await env.call(env.wang, "POST", f"/projects/{project}/files/upload", 409, json=body)
    env.uc.give(str(project), "WRITE", env.wang)
    await env.call(env.wang, "POST", f"/projects/{project}/files/upload", 404, json=body)
    forged = {"files": [{"id": "../x", "name": "b.md"}]}
    await env.call(env.wang, "POST", f"/projects/{project}/files/upload", 404, json=forged)


@pytest.mark.parametrize("name", ["", ".git", "a/b.md", "a\\b.md", "a:b.md"])
async def test_bad_names_are_refused(env: Env, name: str) -> None:
    await env.call(env.lin, "PUT", "/uploads", 422, params={"name": name}, content=b"1")


async def test_new_version_keeps_the_name_and_the_type(env: Env) -> None:
    project = await env.project(files={"表.xlsx": b"1"})
    expected = await env.blob(project, "表.xlsx")
    path = f"/projects/{project}/files/replace"
    bad = {"id": await env.stage("新.docx", b"2"), "name": "新.docx", "expected": expected}
    await env.call(env.lin, "POST", path, 422, json={"path": "表.xlsx", "file": bad})
    good = {"id": await env.stage("新.XLSX", b"2"), "name": "新.XLSX", "expected": expected}
    await env.call(env.lin, "POST", path, json={"path": "表.xlsx", "file": good})
    assert [f["path"] for f in (await env.tree(project))["files"]] == ["首页.md", "表.xlsx"]


async def test_rename_updates_links_in_one_commit(env: Env) -> None:
    project = await env.project(
        files={
            "产品/订单导出.md": EXPORT,
            "产品/说明.md": "见 [导出](订单导出.md)".encode(),
            "运营/退款.md": "见 [导出](../产品/%E8%AE%A2%E5%8D%95%E5%AF%BC%E5%87%BA.md#x)".encode(),
            "别的.md": "没有链接".encode(),
        }
    )
    before = len(env.host.repos[project].commits)
    env.host.reads.clear()
    done = await env.call(
        env.lin,
        "POST",
        f"/projects/{project}/files/rename",
        json={
            "path": "产品/订单导出.md",
            "expected": await env.blob(project, "产品/订单导出.md"),
            "name": "导出规则",
        },
    )
    assert done["path"] == "产品/导出规则.md"
    assert done["updated_links"] == ["产品/说明.md", "运营/退款.md"]
    files = env.host.files(project)
    assert "产品/订单导出.md" not in files
    assert files["产品/导出规则.md"] == EXPORT
    assert files["产品/说明.md"].decode() == "见 [导出](导出规则.md)"
    assert "%E5%AF%BC%E5%87%BA%E8%A7%84%E5%88%99.md#x" in files["运营/退款.md"].decode()
    assert len(env.host.repos[project].commits) == before + 1
    assert "别的.md" not in env.host.reads


async def test_delete_removes_links_and_revert_brings_everything_back(env: Env) -> None:
    project = await env.project(files={"a.md": b"# A", "b.md": b"[A](a.md) x"})
    before = env.host.files(project)
    body = {"path": "a.md", "expected": await env.blob(project, "a.md")}
    done = await env.call(env.lin, "POST", f"/projects/{project}/files/delete", json=body)
    assert env.host.files(project)["b.md"] == b"A x"
    back = await revert(env, project, done["commit"])
    assert env.host.files(project) == before
    again = await revert(env, project, back["commit"])
    assert "a.md" not in env.host.files(project)
    titles = [(h["title"], h["reverts"]) for h in await history(env, project)][:3]
    assert titles == [
        ("恢复：删除：a.md", back["commit"]),
        ("撤销：删除：a.md", done["commit"]),
        ("删除：a.md", None),
    ]
    assert again["commit"] != done["commit"]


async def test_home_is_fixed(env: Env) -> None:
    project = await env.project()
    body = {"path": "首页.md", "expected": await env.blob(project, "首页.md")}
    await env.call(env.lin, "POST", f"/projects/{project}/files/delete", 409, json=body)
    body["name"] = "x.md"
    await env.call(env.lin, "POST", f"/projects/{project}/files/rename", 409, json=body)


async def test_revert_keeps_later_changes_on_other_lines(env: Env) -> None:
    project = await env.project(files={"导出.md": EXPORT})
    second = await env.push(project, {"导出.md": EXPORT.replace(b"5 ", b"10 ")}, message="改上限")
    now = env.host.files(project)["导出.md"] + "示例\n".encode()
    await env.push(project, {"导出.md": now})
    await revert(env, project, second)
    assert env.host.files(project)["导出.md"] == EXPORT + "示例\n".encode()


async def test_revert_names_what_blocks_it(env: Env) -> None:
    project = await env.project(files={"导出.md": EXPORT, "表.xlsx": b"\x001"})
    second = await env.push(
        project, {"导出.md": EXPORT.replace(b"5 ", b"10 "), "表.xlsx": b"\x002"}, message="改上限"
    )
    other = EXPORT.replace(b"5 ", b"10 ") + "示例\n".encode()
    await env.push(project, {"导出.md": other}, message="补示例")
    await env.push(project, {"导出.md": other.replace(b"10 ", b"8 ")}, message="又改上限")
    said = await revert(env, project, second, 409)
    assert said["code"] == "REVERT_BLOCKED"
    assert [b["title"] for b in said["details"]["blocked_by"]] == ["又改上限"]
    assert env.host.files(project)["表.xlsx"] == b"\x002"


async def test_revert_of_a_binary_file_changed_again_is_blocked(env: Env) -> None:
    project = await env.project(files={"表.xlsx": b"\x001"})
    second = await env.push(project, {"表.xlsx": b"\x002"}, message="二")
    await env.push(project, {"表.xlsx": b"\x003"}, message="三")
    said = await revert(env, project, second, 409)
    assert [b["title"] for b in said["details"]["blocked_by"]] == ["三"]


async def test_reverting_a_large_file_reuses_the_stored_one(env: Env) -> None:
    project = await env.project()
    old = await upload(env, project, "图.png", b"old-image")
    await upload(env, project, "图.png", b"new-image", expected=await env.blob(project, "图.png"))
    newest = (await history(env, project))[0]
    env.host.reads.clear()
    await revert(env, project, newest["commit"])
    assert "图.png" not in env.host.reads
    params = {"path": "图.png"}
    r = await env.call(env.lin, "GET", f"/projects/{project}/raw", params=params)
    assert r.content == b"old-image"
    assert old["path"] == "图.png"


async def test_first_commit_cannot_be_reverted(env: Env) -> None:
    project = await env.project()
    assert (await revert(env, project, (await env.tree(project))["commit"], 409))["code"] == (
        "FIRST_COMMIT"
    )


async def test_a_missing_commit_is_not_called_a_missing_file(env: Env) -> None:
    project = await env.project(files={"a.md": b"1"})
    path = f"/projects/{project}/commits/{'f' * 40}"
    for method, action in (("GET", "diff"), ("POST", "revert")):
        refused = await env.call(env.lin, method, f"{path}/{action}", 404)
        assert refused["code"] == "COMMIT_NOT_FOUND"


async def test_history_follows_renames_and_pages(env: Env) -> None:
    project = await env.project(files={"旧.md": b"0"})
    for i in range(1, 5):
        await env.push(project, {"旧.md": str(i).encode()}, message=f"改 {i}")
    body = {"path": "旧.md", "expected": await env.blob(project, "旧.md"), "name": "新.md"}
    await env.call(env.lin, "POST", f"/projects/{project}/files/rename", json=body)
    message = "改成 5\n\nEdited-By: 通用助手\nSource: 纪要.docx\n"
    await env.push(project, {"新.md": b"5"}, message=message, author="林晓")
    found = await history(env, project, path="新.md")
    assert [h["title"] for h in found] == [
        "改成 5",
        "重命名：旧.md 改为 新.md",
        "改 4",
        "改 3",
        "改 2",
        "改 1",
        "本机改的",
    ]
    assert (found[0]["edited_by"], found[0]["source"], found[0]["local"]) == (
        "通用助手",
        "纪要.docx",
        False,
    )
    assert found[2]["local"] is True


async def test_diff_by_line_and_by_cell(env: Env) -> None:
    project = await env.project(
        files={"导出.md": EXPORT, "表.csv": "城市,上限\n北京,600\n".encode()}
    )
    commit = await env.push(
        project,
        {
            "导出.md": EXPORT.replace(b"5 ", b"10 "),
            "表.csv": "城市,上限\n北京,650\n".encode(),
            "图.bin": b"\x00\x01",
        },
    )
    seen = await env.call(env.lin, "GET", f"/projects/{project}/commits/{commit}/diff")
    by_path = {f["path"]: f for f in seen["files"]}
    lines = by_path["导出.md"]["hunks"][0]["lines"]
    changed = [(x["op"], x["text"], x["marks"]) for x in lines if x["op"] != " "]
    assert changed == [
        ("-", "单次最多导出 5 万行", [[7, 8]]),
        ("+", "单次最多导出 10 万行", [[7, 9]]),
    ]
    assert by_path["表.csv"]["cells"] == [{"sheet": "", "cell": "B2", "old": "600", "new": "650"}]
    assert (by_path["图.bin"]["way"], by_path["图.bin"]["new_size"]) == ("size", 2)
    first = (await history(env, project))[-1]["commit"]
    shown = await env.call(env.lin, "GET", f"/projects/{project}/commits/{first}/diff")
    assert [f["path"] for f in shown["files"]] == ["首页.md"]


async def test_rows_are_lined_up_before_cells_are_compared(env: Env) -> None:
    before = "城市,上限,说明\n北京,600,一\n上海,500,二\n广州,400,三\n"
    after = "城市,上限,说明\n天津,300,新\n北京,650,一\n广州,400,三\n"
    project = await env.project(files={"表.csv": before.encode()})
    parent = (await env.tree(project))["commit"]
    commit = await env.push(project, {"表.csv": after.encode()})
    seen = await env.call(env.lin, "GET", f"/projects/{project}/commits/{commit}/diff")
    [found] = seen["files"]
    assert seen["parent"] == parent
    assert found["cells"] == [{"sheet": "", "cell": "B3", "old": "600", "new": "650"}]
    assert [(r["op"], r["row"], r["values"]) for r in found["rows"]] == [
        ("+", 2, ["天津", "300", "新"]),
        ("-", 3, ["上海", "500", "二"]),
    ]
    assert (found["added"], found["removed"]) == (2, 2)


def test_large_rules() -> None:
    rules = LargeRules.parse("*.png filter=lfs diff=lfs merge=lfs -text\n*.md text\n")
    assert rules.covers("a/b.png")
    assert not rules.covers("a.md")
    text = rules.with_paths(["数据/大 [1].csv"])
    assert LargeRules.parse(text).covers("数据/大 [1].csv")
    assert text.startswith("*.png")
