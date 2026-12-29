from __future__ import annotations

import io
from uuid import UUID

import openpyxl
import pytest
from conftest import Env
from openpyxl.utils import get_column_letter


def workbook(rows: list[list[object]]) -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "十二月"
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


async def test_search_words_in_any_order_only_in_visible_projects(env: Env) -> None:
    project = await env.project(
        "订单后台",
        {
            "产品/订单导出.md": "# 说明\n\n单次最多导出 5 万行，上限可以调".encode(),
            "导出上限.md": b"x",
            ".隐藏/导出上限.md": b"x",
        },
    )
    hidden = await env.project("薪酬", {"导出上限.md": b"x"}, visibility="private")
    seen = await env.call(env.wang, "GET", "/search", params={"q": "上限 导出"})
    assert [(h["path"], h["in_name"]) for h in seen["items"]] == [
        ("导出上限.md", True),
        ("产品/订单导出.md", False),
    ]
    assert seen["total"] == 2
    assert "最多导出" in seen["items"][1]["snippet"]
    assert {h["editable"] for h in seen["items"]} == {False}
    assert (await env.call(env.lin, "GET", "/search", params={"q": "导出上限"}))["total"] == 3
    only = {"q": "导出上限", "project_id": str(hidden)}
    assert (await env.call(env.wang, "GET", "/search", params=only))["total"] == 0
    found = await env.call(env.lin, "GET", "/search", params={"q": "订单"})
    assert [p["name"] for p in found["projects"]] == ["订单后台"]
    assert found["projects"][0]["id"] == str(project)


async def test_snippets_show_the_words_a_reader_sees(env: Env) -> None:
    text = (
        "---\ntitle: 退款\n---\n\n# 退款 `规则`\n\n"
        '> - **七天内**可以[申请退款](../规则/退款.md "规则")\n\n'
        "| 渠道 | 时效 |\n| --- | :-: |\n| 支付宝 | 3 天 |\n\n"
        "```mermaid\nA --> B\n```\n<br>\n1. 人工审核\n"
    )
    await env.project(files={"退款.md": text.encode()})
    seen = await env.call(env.lin, "GET", "/search", params={"q": "支付宝"})
    assert seen["items"][0]["snippet"] == (
        "退款 规则 七天内可以申请退款 渠道 时效 支付宝 3 天 A --> B 人工审核"
    )


async def test_search_says_when_the_first_index_is_not_ready(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_jobs import JobContext, NoParams
    from atlas_wiki.search import IndexUpdater, UpdateIndexJob

    async def not_yet(self: IndexUpdater, project: UUID) -> None:
        return None

    with monkeypatch.context() as slow:
        slow.setattr(IndexUpdater, "run", not_yet)
        project = await env.project("采购制度", {"a.md": b"x"}, visibility="private")
        only = {"q": "采购", "project_id": str(project)}
        assert (await env.call(env.lin, "GET", "/search", params=only))["indexing"]
        assert not (await env.call(env.wang, "GET", "/search", params=only))["indexing"]
    job = UpdateIndexJob(env.wiki.sessions, env.wiki.updater)
    await job.execute(JobContext.__new__(JobContext), NoParams())
    found = await env.call(env.lin, "GET", "/search", params=only)
    assert found["total"] and not found["indexing"]


async def test_an_archived_project_is_only_searched_from_inside(env: Env) -> None:
    project = await env.project(files={"a.md": "苹果".encode()})
    await env.call(env.lin, "POST", f"/projects/{project}/archive", json={"archived": True})
    params = {"q": "苹果"}
    assert (await env.call(env.lin, "GET", "/search", params=params))["total"] == 0
    params["project_id"] = str(project)
    assert (await env.call(env.lin, "GET", "/search", params=params))["total"] == 1


async def test_search_follows_changes_deletes_and_archives(env: Env) -> None:
    project = await env.project(files={"a.md": "苹果".encode(), "b.md": "香蕉".encode()})
    await env.push(project, {"a.md": "葡萄".encode(), "b.md": None})
    for word, total in (("苹果", 0), ("香蕉", 0), ("葡萄", 1)):
        assert (await env.call(env.lin, "GET", "/search", params={"q": word}))["total"] == total
    figures = (await env.call(env.lin, "GET", "/projects"))["items"][0]
    assert figures["files"] == 2


async def test_a_digital_employee_only_offers_what_both_can_see(env: Env) -> None:
    one = await env.project("甲项目", {"a.md": "导出".encode()}, visibility="private")
    await env.project("乙项目", {"b.md": "导出".encode()}, visibility="private")
    robot = env.uc.add("数据助手", "robot", kind="digital")
    env.uc.give(str(one), "READ", robot)
    params = {"q": "导出", "agent_uid": robot.uid}
    seen = await env.call(env.lin, "GET", "/search", params=params)
    assert [h["project_name"] for h in seen["items"]] == ["甲项目"]


async def test_lost_push_notice_is_picked_up_by_polling(env: Env) -> None:
    from atlas_jobs import JobContext, NoParams
    from atlas_wiki.search import PollHeadsJob, UpdateIndexJob

    project = await env.project(files={"a.md": "苹果".encode()})
    env.host.push(project, {"a.md": "葡萄".encode()})
    ctx = JobContext.__new__(JobContext)
    wiki = env.wiki
    await PollHeadsJob(wiki.sessions, wiki.host).execute(ctx, NoParams())
    await UpdateIndexJob(wiki.sessions, wiki.updater).execute(ctx, NoParams())
    assert (await env.call(env.lin, "GET", "/search", params={"q": "葡萄"}))["total"] == 1


async def test_push_notice_only_from_coderepo(env: Env) -> None:
    project = await env.project()
    r = await env.http.post(
        "/internal/v1/pushes",
        json={"key": str(project), "commit": "a" * 40},
        headers={"X-Caller-App": "other", "X-Tenant-Id": str(env.lin.tenant)},
    )
    assert r.status_code == 403


async def test_text_preview_and_content_is_fetched_once(env: Env) -> None:
    project = await env.project(files={"脚本.html": b"<script>1</script>"})
    params = {"path": "脚本.html"}
    env.host.reads.clear()
    for _ in range(2):
        seen = await env.call(env.lin, "GET", f"/projects/{project}/preview", params=params)
    assert (seen["view"], seen["text"]) == ("text", "<script>1</script>")
    assert env.host.reads == []
    r = await env.call(env.lin, "GET", f"/projects/{project}/raw", params=params)
    assert r.headers["content-disposition"].startswith("attachment")
    assert "sandbox" in r.headers["content-security-policy"]


async def test_csv_is_shown_as_a_table(env: Env) -> None:
    table = '城市\t上限\n北京\t"6,00"\n\t\n'.encode()
    long = "行\n" + "\n".join(str(n) for n in range(3000))
    project = await env.project(files={"表.tsv": table, "长.csv": long.encode()})
    path = f"/projects/{project}/preview"
    seen = await env.call(env.lin, "GET", path, params={"path": "表.tsv"})
    assert (seen["kind"], seen["view"]) == ("csv", "sheets")
    rows = [["城市", "上限"], ["北京", "6,00"]]
    assert seen["sheets"] == [{"name": "", "rows": rows, "truncated": False}]
    cut = (await env.call(env.lin, "GET", path, params={"path": "长.csv"}))["sheets"][0]
    assert (len(cut["rows"]), cut["truncated"]) == (2000, True)


async def test_sheet_preview_shows_values_formulas_and_cuts(env: Env) -> None:
    wide = [[f"列{i}" for i in range(120)], [1, 2.5, True, "=A2+B2"]]
    project = await env.project(files={"表.xlsx": workbook(wide)})
    seen = await env.call(
        env.lin, "GET", f"/projects/{project}/preview", params={"path": "表.xlsx"}
    )
    [sheet] = seen["sheets"]
    assert (sheet["name"], len(sheet["rows"][0]), sheet["truncated"]) == ("十二月", 100, True)
    assert sheet["rows"][1][:4] == ["1", "2.5", "TRUE", "=A2+B2"]
    assert get_column_letter(100) == "CV"


async def test_word_is_converted_once_and_failures_are_kept(env: Env) -> None:
    project = await env.project(files={"制度.docx": b"PK-not-really"})
    params = {"path": "制度.docx"}
    path = f"/projects/{project}/preview"
    assert (await env.call(env.lin, "GET", path, params=params))["state"] == "running"
    await env.settle()
    assert (await env.call(env.lin, "GET", path, params=params))["state"] == "ready"
    pdf = await env.call(env.lin, "GET", f"/projects/{project}/converted", params=params)
    assert pdf.content.startswith(b"%PDF")
    assert env.converter.asked == 1
    env.converter.status = 400
    await env.push(project, {"坏.docx": b"PK-broken"})
    params = {"path": "坏.docx"}
    for _ in range(2):
        await env.settle()
        seen = await env.call(env.lin, "GET", path, params=params)
    assert (seen["state"], seen["reason"]) == ("failed", "文件已加密或损坏，无法预览")
    assert env.converter.asked == 2


async def test_converter_down_is_not_remembered_as_a_bad_file(env: Env) -> None:
    project = await env.project(files={"制度.docx": b"PK"})
    path, params = f"/projects/{project}/preview", {"path": "制度.docx"}
    env.converter.down = True
    await env.call(env.lin, "GET", path, params=params)
    await env.settle()
    seen = await env.call(env.lin, "GET", path, params=params)
    assert (seen["state"], seen["reason"]) == ("failed", "预览服务暂不可用，请稍后再试")
    env.converter.down = False
    env.wiki.converter._down_until = 0.0
    env.converter.status = 500
    await env.call(env.lin, "GET", path, params=params)
    await env.settle()
    assert (await env.call(env.lin, "GET", path, params=params))["state"] == "failed"
    env.converter.status = 200
    env.wiki.converter._down_until = 0.0
    assert (await env.call(env.lin, "GET", path, params=params))["state"] == "running"


async def test_new_office_files_are_converted_ahead(env: Env) -> None:
    project = await env.project()
    await env.push(project, {f"{i}.docx": f"PK{i}".encode() for i in range(6)})
    assert env.converter.asked == 0
    await env.push(project, {"新.pptx": b"PK"})
    assert env.converter.asked == 1


async def test_reading_text_for_agents_in_parts(env: Env) -> None:
    project = await env.project(files={"长.txt": "字".encode() * 30})
    params = {"path": "长.txt", "offset": 20, "limit": 20}
    seen = await env.call(env.lin, "GET", f"/projects/{project}/text", params=params)
    assert (seen["text"], seen["total"]) == ("字" * 10, 30)
