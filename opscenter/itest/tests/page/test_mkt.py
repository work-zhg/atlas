from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    choose,
    dialog,
    field,
    row,
    row_action,
    search,
    toast,
)
from atlas_itest.walk import quiet
from conftest import BASIC, OPS, UI, Desk, tab
from playwright.sync_api import Locator, Page, expect

Console = Callable[..., Page]
Watch = Callable[..., PageProblems]
MODELS, SKILLS = "/modelgateway-ops-ui/market", "/skill-ops-ui/market"
GATEWAY, SKILL = "/model/api/v1", "/skill/api/v1"
PROVIDER = "其他（Anthropic 兼容）"
WHY = "集成测试用完，撤下来"


def offered(api, name: str) -> bool:
    return any(m["name"] == name for m in api.get(f"{GATEWAY}/market/models"))


def usable(api, name: str) -> bool:
    return any(m["name"] == name for m in api.get(f"{GATEWAY}/models"))


@pytest.mark.case("MKT-P01")
def test_mkt_p01(
    desk: Desk, console: Console, companies, api_as, watch: Watch, screens: Screens
) -> None:
    source = api_as(companies["agent"], "甲管理员")
    url = source.get(f"{GATEWAY}/me")["gateway_url"].rstrip("/")
    asked = {"label": f"上架用{desk.mark}", "models": [desk.config.chat_model]}
    key = source.post(f"{GATEWAY}/keys/me", asked)["secret"]
    company = desk.open("用市场模型", *BASIC)
    boss, other = desk.boss(company), api_as(companies["jia"], "甲管理员")
    name = f"itest-{desk.mark}"
    page = console(MODELS)
    watch(page, r"DELETE .*/market/models/.+ 返回 409")
    button(page, "上架模型").click()
    box = dialog(page, "上架模型")
    choose(page, box.locator(".ant-select").first, PROVIDER, typed="其他")
    field(box, "上游模型").fill(desk.config.chat_model)
    field(box, "接口地址").fill(url)
    field(box, "API Key").fill(key)
    button(box, "测试连接").click()
    expect(box.locator(".ant-alert")).to_contain_text("连接正常", timeout=90_000)
    screens.take(page, "连接正常")
    field(box, "显示名称").fill(f"测试模型 {desk.mark}")
    field(box, "模型 ID").fill(name)
    field(box, "上下文长度").fill("32768")
    try:
        button(box, "上架").click()
        toast(page, "已上架")
        line = row(page, name)
        expect(line).to_contain_text("已上架")
        assert key not in page.content()
        screens.take(page, "列表里有了")
        line.click()
        shown = page.locator(".ant-drawer-open").last
        expect(shown).to_be_visible()
        quiet(page)
        assert key not in shown.inner_text()
        screens.take(page, "详情里的密钥")
        page.keyboard.press("Escape")
        expect(page.locator(".ant-drawer-open")).to_have_count(0)
        assert offered(other, name)
        row_action(page, line, "添加到企业")
        box = dialog(page, "添加到企业")
        choose(page, box.locator(".ant-select").first, company.code, typed=company.code)
        box.locator(".ant-modal-title").click()
        button(box, "添加").click()
        toast(page, "已添加到 1 个企业")
        assert usable(boss, name)
        row_action(page, line, "删除")
        box = page.locator(".ant-modal-confirm").last
        button(box, "删除").click()
        said = page.locator(".ant-message-notice").filter(has_text="还有企业")
        expect(said.first).to_be_visible()
        print("有企业在用时删除：", said.first.inner_text())
        screens.take(page, "有企业在用删不掉")
        page.keyboard.press("Escape")
        page.reload()
        quiet(page)
        row_action(page, line, "下架")
        box = dialog(page, "下架「")
        field(box, "下架原因").fill(WHY)
        button(box, "下架").click()
        toast(page, "已下架")
        expect(line).to_contain_text("已下架")
        screens.take(page, "已下架")
        assert not offered(other, name)
        assert usable(boss, name)
        mine = boss.post(f"{GATEWAY}/keys/me", {"label": "试一句", "models": [name]})["secret"]
        assert speak(url, mine, name)
        page.goto(f"{desk.config.base_url}{UI}/tenants/{company.id}")
        pane = tab(page, "模型")
        given = row(pane, name)
        expect(given).to_contain_text("运营添加")
        row_action(page, given, "移除")
        box = page.locator(".ant-modal-confirm").last
        button(box, "移除").click()
        toast(page, "已移除")
        screens.take(page, "从企业移除")
        page.goto(f"{desk.config.base_url}{MODELS}")
        quiet(page)
        row_action(page, line, "删除")
        button(page.locator(".ant-modal-confirm").last, "删除").click()
        toast(page, "已删除")
        expect(line).to_have_count(0)
        screens.take(page, "删掉以后")
    finally:
        clear(desk, name)
    same = "SELECT id FROM gw_market_model WHERE name = %(n)s"
    assert desk.rows("atlas_modelgateway", same, n=name) == []
    kept = desk.rows(
        "atlas_opscenter",
        "SELECT action, result, detail::text AS detail FROM ops_audit"
        " WHERE at >= now() - interval '15 minutes'"
        " AND (detail::text LIKE %(n)s OR target::text LIKE %(n)s) ORDER BY id",
        n=f"%{name}%",
    )
    print("审计：", [(a["action"], a["result"]) for a in kept])
    assert kept
    assert all(key not in a["detail"] for a in kept)


def speak(url: str, key: str, model: str) -> str:
    import httpx

    body = {
        "model": model,
        "max_tokens": 200,
        "messages": [{"role": "user", "content": "只回答两个字：你好"}],
    }
    head = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    got = httpx.post(f"{url}/v1/messages", json=body, headers=head, timeout=120, trust_env=False)
    assert got.status_code == 200, got.text[:300]
    return str(got.json()["content"])


def clear(desk: Desk, name: str) -> None:
    base = f"{OPS}/systems/modelgateway/proxy/market"
    for model in desk.api.get(f"{base}/models"):
        if model["name"] != name:
            continue
        for tenant in desk.opened:
            for given in desk.api.get(f"{base}/tenants/{tenant}/adoptions"):
                if given["name"] == name:
                    desk.api.delete(f"{base}/tenants/{tenant}/adoptions/{given['adoption']['id']}")
        desk.api.delete(f"{base}/models/{model['id']}")


def pack(folder: Path, slug: str, text: str, with_card: bool = True) -> Path:
    card = f"---\nname: {slug}\ndescription: 集成测试用的技能，{text}\n---\n\n# 测试\n\n{text}\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as packed:
        packed.writestr("SKILL.md" if with_card else "README.md", card)
    file = folder / f"{slug}-{len(list(folder.glob('*.zip')))}.zip"
    file.write_bytes(buffer.getvalue())
    return file


def upload(page: Page, box: Locator, file: Path) -> None:
    box.locator("input[type='file']").set_input_files(str(file))
    expect(box.locator(".ant-upload-list-item")).to_contain_text(file.name)
    button(box, "发布").click()


@pytest.mark.case("MKT-P02")
def test_mkt_p02(
    desk: Desk, console: Console, page_as, watch: Watch, screens: Screens, tmp_path: Path
) -> None:
    company = desk.open("装市场技能", *BASIC)
    boss = desk.boss(company)
    slug = f"itest-{desk.mark}"
    page = console(SKILLS)
    watch(page, r"POST .*/market/skills 返回 4\d\d")
    try:
        button(page, "发布技能").click()
        upload(page, dialog(page, "发布技能"), pack(tmp_path, slug, "第一版"))
        toast(page, f"已发布「{slug}」v1")
        search(page, "搜索技能", slug)
        line = row(page, slug)
        expect(line).to_contain_text("已上架")
        expect(line).to_contain_text("v1")
        screens.take(page, "发布了第一版")
        button(line, "发布新版本").click()
        upload(page, dialog(page, "新版本"), pack(tmp_path, slug, "第二版"))
        toast(page, f"已发布「{slug}」v2")
        expect(line).to_contain_text("v2")
        row_action(page, line, "版本记录")
        shown = page.locator(".ant-drawer-open").last
        expect(row(shown, re.compile("^v[12]"))).to_have_count(2)
        screens.take(page, "两个版本")
        page.keyboard.press("Escape")
        button(page, "发布技能").click()
        box = dialog(page, "发布技能")
        upload(page, box, pack(tmp_path, f"{slug}-bad", "缺说明", with_card=False))
        said = box.locator(".ant-alert, .ops-error, [role='alert']").first
        expect(said).to_be_visible(timeout=20_000)
        print("缺少 SKILL.md 时说：", said.inner_text())
        expect(said).to_contain_text("SKILL.md")
        screens.take(page, "缺少说明文件")
        button(box, "取消").click()
        mine = page_as(company, "丙管理员", "/atlas-ui/skills/market")
        watch(mine)
        mine.get_by_placeholder("搜索技能").fill(slug)
        button(mine, "安装").click()
        ask = mine.locator(".ant-modal-confirm").last
        ask.locator(".ant-btn-primary").click()
        toast(mine, "已安装")
        expect(mine.locator(".ant-tag").filter(has_text="已安装 v2")).to_be_visible()
        screens.take(mine, "装上的是新版本")
        row_action(page, line, "版本记录")
        shown = page.locator(".ant-drawer-open").last
        for version in ("v2", "v1"):
            row_action(page, row(shown, re.compile(f"^{version}")), "下架")
            box = dialog(page, f"下架「{slug}」{version}")
            field(box, "下架原因").fill(WHY)
            button(box, "下架").click()
            toast(page, "已下架")
            expect(row(shown, re.compile(f"^{version}"))).to_contain_text("已下架")
            expect(row(shown, re.compile(f"^{version}"))).to_contain_text(WHY)
        screens.take(page, "两个版本都下架")
        page.keyboard.press("Escape")
        expect(line).to_contain_text("已下架")
    finally:
        base = f"{OPS}/systems/skill/proxy/market/skills"
        for skill in desk.api.get(base):
            for v in skill["versions"]:
                if skill["slug"].startswith(slug) and v["status"] == "published":
                    path = f"{base}/{skill['slug']}/versions/{v['version']}/revoke"
                    desk.api.post(path, {"reason": WHY})
    assert slug not in {s["slug"] for s in boss.get(f"{SKILL}/market/skills") if s["latest"]}
    kept = desk.rows(
        "atlas_skill",
        "SELECT v.version, v.status, v.status_reason FROM market_skill_version v"
        " JOIN market_skill s ON s.uuid = v.market_skill_uuid WHERE s.slug = %(s)s ORDER BY 1",
        s=slug,
    )
    print(kept)
    assert [(v["status"], v["status_reason"]) for v in kept] == [("revoked", WHY)] * 2
