from __future__ import annotations

import re
from collections.abc import Callable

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
    toast,
)
from atlas_itest.kit import until
from conftest import ADMIN, MEMBER, Gateway, Lab, confirm, new_chat
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
MODEL = "/model/api/v1"


def fill_account(
    page: Page, provider: str, name: str, url: str, secret: str, model: str
) -> Locator:
    button(page, "登记账号").click()
    box = dialog(page, "登记账号")
    choose(page, box.locator(".ant-select").first, provider, typed="其他")
    field(box, "账号名").fill(name)
    box.locator("input[id*='endpoints']").first.fill(url)
    field(box, "密钥").fill(secret)
    box.get_by_role("textbox", name="试用的上游模型（可不填）").fill(model)
    return box


def test_link(box: Locator, passed: bool) -> None:
    button(box, "测试连接").click()
    expect(box.get_by_text("连接正常" if passed else "有步骤没通过")).to_be_visible(timeout=60_000)


test_link.__test__ = False  # type: ignore[attr-defined]


@pytest.mark.case("MDL-P01")
def test_mdl_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, gateway: Gateway) -> None:
    page = ui(ADMIN, "/models/accounts")
    watch(page)
    names = {"一": lab.named("账号一"), "二": lab.named("账号二")}
    provider = "其他（Anthropic 兼容）"
    print("OpenAI 格式没有测：qwen 经模型平台只有 Anthropic 格式")
    for kind, name in names.items():
        box = fill_account(page, provider, name, gateway.url, gateway.key, lab.config.chat_model)
        test_link(box, True)
        screens.take(page, f"账号{kind}测试通过")
        button(box, "登记").click()
        toast(page, "已登记")
    line = row(page, names["二"])
    button(line, "编辑").click()
    box = dialog(page, "编辑账号")
    wrong = f"demo_{lab.mark}_wrong"
    field(box, "密钥").fill(wrong)
    test_link(box, False)
    screens.take(page, "密钥错误")
    said = box.inner_text()
    assert re.search("密钥|认证|鉴权|401", said), said
    assert wrong not in said
    field(box, "密钥").fill(gateway.key)
    button(box, "保存").click()
    toast(page, "已保存")
    page.reload()
    expect(row(page, names["二"])).to_be_visible()
    assert gateway.key not in page.content()
    ids = {
        a["name"]: a["id"]
        for a in lab.admin.get(f"{MODEL}/accounts")
        if a["name"] in names.values()
    }
    assert len(ids) == 2
    for each in ids.values():
        found = str(lab.admin.get(f"{MODEL}/accounts/{each}"))
        assert gateway.key not in found
        assert gateway.key[-4:] in found

    models = {}
    page.goto(f"{lab.config.base_url}/atlas-ui/models")
    for kind, name in names.items():
        models[kind] = f"{lab.slug()}-{len(models)}"
        button(page, "登记模型").click()
        box = dialog(page, "添加模型")
        field(box, "模型名").fill(models[kind])
        choose(page, box.locator(".ant-select").filter(has_text="账号").first, name)
        box.get_by_placeholder(re.compile("上游模型")).fill(lab.config.chat_model)
        button(box.locator(".ant-modal-footer"), "添加").click()
        toast(page, "已添加")
        expect(row(page, models[kind])).to_contain_text("可用")
    screens.take(page, "两个模型")
    accounts = lab.rows(
        "SELECT * FROM gw_account WHERE name = ANY(%(n)s)",
        "atlas_modelgateway",
        n=[*names.values()],
    )
    assert len(accounts) == 2
    for a in accounts:
        assert a["enabled"]
        assert gateway.key not in str(a)
        assert gateway.key.endswith(a["secret_tail"])
        assert not a["check_error"]
    routes = lab.rows(
        "SELECT m.name, m.enabled, r.account_uuid::text AS account FROM gw_model m"
        " JOIN gw_route r ON r.model_uuid = m.uuid WHERE m.name = ANY(%(n)s)",
        "atlas_modelgateway",
        n=[*models.values()],
    )
    assert {r["name"]: (r["enabled"], r["account"]) for r in routes} == {
        models[kind]: (True, ids[name]) for kind, name in names.items()
    }
    audits = lab.rows(
        "SELECT detail::text AS d FROM gw_audit WHERE tenant_uuid = %(t)s AND created_at >"
        " now() - interval '30 minutes'",
        "atlas_modelgateway",
        t=lab.company.id,
    )
    assert audits
    assert not any(gateway.key in a["d"] or wrong in a["d"] for a in audits)


@pytest.mark.case("MDL-P02")
def test_mdl_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, gateway: Gateway) -> None:
    name = gateway.model("停用用", gateway.key)
    agent = lab.agent("用自己的模型", model={"model": name, "max_output_tokens": 1024})
    gateway.allow(agent, [name])
    admin = ui(ADMIN, "/models")
    watch(admin)
    chat = new_chat(lab, ui, MEMBER, agent)
    watch(chat.page)
    chat.ask("回复「一」")

    def switch(action: str, shown: str) -> None:
        admin.goto(f"{lab.config.base_url}/atlas-ui/models")
        row(admin, name).click()
        row_action(admin, admin.locator(".ant-drawer-open").filter(has_text=name), action)
        if admin.locator(".ant-modal-confirm").count():
            confirm(admin, action)
        until(lambda: enabled() == (action == "启用"), 15, 1)
        admin.goto(f"{lab.config.base_url}/atlas-ui/models")
        expect(row(admin, name)).to_contain_text(shown)

    def enabled() -> bool:
        found = lab.rows(
            "SELECT enabled FROM gw_model WHERE name = %(n)s", "atlas_modelgateway", n=name
        )
        return bool(found[0]["enabled"])

    switch("停用", "已停用")
    screens.take(admin, "已停用")
    chat.send("回复「二」")
    alert = chat.page.locator(".ant-alert").filter(has_text=re.compile("模型"))
    expect(alert.first).to_be_visible(timeout=90_000)
    screens.take(chat.page, "停用以后发消息")
    said = alert.first.inner_text()
    assert re.search("停用|用不了|不可用|换", said), said
    failed = lab.runs(chat.thread)[1:]
    assert all(r["status"] == "failed" and r["error_kind"] for r in failed)
    switch("启用", "可用")
    before = len(lab.runs(chat.thread))
    chat.page.reload()
    chat.send("回复「三」")
    until(lambda: len(lab.runs(chat.thread)) > before, 30, 1)
    last = lab.runs(chat.thread)[-1]["uuid"]
    assert lab.finished(MEMBER, last)["status"] == "succeeded"
    expect(chat.answers.last).to_contain_text("三")


@pytest.mark.case("MDL-P03")
def test_mdl_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    page = ui(MEMBER, "/models/keys")
    watch(page)
    label = lab.named("脚本")
    button(page, "新建 Key").click()
    box = dialog(page, "新建 Key")
    field(box, "用途").fill(label)
    box.get_by_role("checkbox", name=re.compile(re.escape(lab.config.chat_model))).check()
    box.locator(".ant-form-item").filter(has_text="到期").locator(".ant-select").last.click()
    page.locator(".ant-select-item-option").filter(has_text="30 天后").click()
    button(box, "新建").click()
    shown = dialog(page, "已新建 Key")
    expect(shown).to_contain_text("只显示这一次")
    text = shown.inner_text()
    secret = re.search(r"sk-[\w-]{16,}", text)
    assert secret, "没有显示完整的 Key"
    assert "ANTHROPIC_AUTH_TOKEN" in text
    screens.take(page, "完整的 Key 只在这里")
    button(shown, "我已保存").click()
    line = row(page, label)
    expect(line).to_contain_text(secret.group()[-4:])
    assert secret.group() not in page.content()
    api = lab.api(MEMBER)
    assert secret.group() not in str(api.get(f"{MODEL}/keys/me"))
    query = "SELECT * FROM gw_api_key WHERE label = %(n)s"
    (kept,) = lab.rows(query, "atlas_modelgateway", n=label)
    assert (kept["key_type"], str(kept["user_uuid"])) == ("user", lab[MEMBER].id)
    assert kept["status"] == "active"
    assert secret.group() not in str(kept)
    row_action(page, line, "重置")
    confirm(page, "重置")
    again = dialog(page, "已重置")
    fresh = re.search(r"sk-[\w-]{16,}", again.inner_text())
    assert fresh
    assert fresh.group() != secret.group()
    button(again, "我已保存").click()
    row_action(page, line, "停用")
    confirm(page, "停用")
    toast(page, "已停用")
    expect(line).to_contain_text("停用")
    row_action(page, line, "删除")
    confirm(page, "删除")
    expect(line).to_have_count(0)
    assert lab.rows(query, "atlas_modelgateway", n=label) == []
