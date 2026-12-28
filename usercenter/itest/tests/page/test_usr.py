from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from atlas_itest.browser import (
    button,
    dialog,
    field,
    fill_sign_in,
    menu_item,
    row,
    row_action,
    toast,
)
from atlas_itest.company import new_password
from atlas_itest.kit import Kit
from conftest import ADMIN, UC, detail, goto, pick_dept
from playwright.sync_api import Page, expect

SEARCH = "搜索姓名、账号、邮箱、手机"


def fill_user(page: Page, name: str, account: str, email: str, phone: str, dept: str) -> None:
    box = dialog(page, "新建用户")
    field(box, "姓名").fill(name)
    field(box, "账号").fill(account)
    field(box, "邮箱").fill(email)
    field(box, "手机").fill(phone)
    if box.locator(".ant-select-selection-placeholder").count():
        pick_dept(page, box, dept)
    button(box, "保存").click()


def segment(page: Page, name: str):
    return page.locator(".ant-segmented-item").filter(has_text=re.compile(f"^{name}"))


@pytest.mark.case("USR-P01")
def test_usr_p01(kit: Kit, ui, watch, screens) -> None:
    boss = kit.person("甲用户管理员", {"用户中心": "UC_USER_ADMIN"})
    dept = kit.dept("研发部")
    page = ui(boss, "/users")
    watch(page, r"POST .*/users 返回 409")
    name, account = kit.named("新人"), kit.account()
    email = f"{account}@example.com"
    button(page, "新建用户").click()
    fill_user(page, name, account, email, "13900000003", dept.name)
    info = page.locator(".ant-modal-confirm").filter(has_text=f"用户已创建 · {name}")
    expect(info).to_contain_text(f"企业代码{kit.company.code}")
    expect(info).to_contain_text(f"账号{account}")
    expect(info).to_contain_text("只显示这一次")
    temp = info.locator(".uc-once-row").filter(has_text="临时密码").locator(".uc-mono").inner_text()
    temp = temp.strip()
    assert len(temp) >= 8
    screens.take(page, "登录信息")
    button(info, "我已保存").click()

    page.get_by_placeholder(SEARCH).fill(account)
    row(page, name).click()
    expect(detail(page, "邮箱")).to_have_text(email)
    expect(page.locator("h1")).to_contain_text("未激活")
    assert temp not in page.content()
    screens.take(page, "详情里没有临时密码")

    goto(kit, page, "/uc-ui/users")
    button(page, "新建用户").click()
    fill_user(page, name, account, f"x{email}", "", dept.name)
    toast(page, "账号已存在")
    fill_user(page, name, kit.account(), email, "", dept.name)
    toast(page, "邮箱已被其他用户使用")
    box = dialog(page, "新建用户")
    field(box, "账号").fill("Zhang San")
    button(box, "保存").click()
    expect(box.get_by_text("账号格式不正确")).to_be_visible()
    expect(box.get_by_text("小写字母、数字、点、下划线，3–32 位")).to_be_visible()
    screens.take(page, "账号格式不对")

    users = kit.rows(
        "SELECT uuid::text AS id, status, user_type, activated_at, dept_uuid::text AS dept"
        " FROM uc_user WHERE account=%(a)s AND tenant_uuid=%(t)s",
        a=account,
        t=kit.company.id,
    )
    user_id = users[0].pop("id")
    assert users == [
        {"status": "active", "user_type": "human", "activated_at": None, "dept": dept.id}
    ]
    saved = kit.rows(
        "SELECT must_change_password AS must, temp_expires_at AS expires, password_hash AS hash"
        " FROM uc_user_credential WHERE user_uuid=%(i)s",
        i=user_id,
    )
    assert (len(saved), saved[0]["must"], saved[0]["hash"] == temp) == (1, True, False)
    left = saved[0]["expires"] - datetime.now(UTC)
    assert timedelta(days=6, hours=23) < left < timedelta(days=7, hours=1)
    audits = kit.audits(user_id, "user.create")
    assert len(audits) == 1
    assert temp not in audits[0]["detail"]


@pytest.mark.case("USR-P02")
def test_usr_p02(kit: Kit, ui, watch, screens) -> None:
    two = kit.person("甲成员二", {"atlas": "ATLAS_MEMBER"})
    ui(two, "/me")
    page = ui(ADMIN, "/users")
    watch(page)
    search = page.get_by_placeholder(SEARCH)
    search.fill(two)
    row_action(page, row(page, two), "停用")
    confirm = page.locator(".ant-modal-confirm").filter(has_text=f"停用用户 · {two}")
    confirm.get_by_placeholder(re.compile("停用原因")).fill("离职")
    button(confirm, "停用").click()
    toast(page, f"已停用 {two}")
    expect(row(page, two)).to_contain_text("已停用")
    screens.take(page, "已停用")
    query = (
        "SELECT status, disabled_reason AS reason, disabled_by::text AS by,"
        " disabled_at IS NULL AS never FROM uc_user WHERE uuid=%(i)s"
    )
    assert kit.rows(query, i=kit[two].id) == [
        {"status": "disabled", "reason": "离职", "by": kit.admin_id, "never": False}
    ]
    assert kit.rows("SELECT id FROM uc_session WHERE user_uuid=%(i)s", i=kit[two].id) == []
    listed = kit.admin.get(f"{UC}/directory/users", q=two)
    assert listed == []

    row(page, two).click()
    expect(detail(page, "停用原因")).to_have_text("离职")
    goto(kit, page, "/uc-ui/users")
    search.fill(ADMIN)
    mine = row(page, "admin").first
    mine.get_by_role("button", name="更多操作").click()
    item = menu_item(page, re.compile("停用"))
    expect(item).to_contain_text("不能停用自己")
    expect(item).to_have_attribute("aria-disabled", "true")
    screens.take(page, "不能停用自己")
    page.keyboard.press("Escape")

    search.fill(two)
    expect(row(page, two)).to_have_count(1)
    row_action(page, row(page, two), "启用")
    toast(page, f"已启用 {two}")
    expect(row(page, two)).to_contain_text("正常")
    row(page, two).click()
    page.get_by_role("tab", name="权限").click()
    expect(page.locator("tbody tr.ant-table-row").filter(has_text="直接授权")).to_contain_text(
        "成员"
    )
    screens.take(page, "启用后授权还在")
    after = kit.rows(
        "SELECT status, disabled_reason, disabled_at FROM uc_user WHERE uuid=%(i)s", i=kit[two].id
    )
    assert after == [{"status": "active", "disabled_reason": None, "disabled_at": None}]
    assert len(kit.rows("SELECT id FROM uc_grant WHERE user_uuid=%(i)s", i=kit[two].id)) == 1


@pytest.mark.case("USR-P03")
def test_usr_p03(kit: Kit, ui, watch, screens) -> None:
    boss = kit.person("甲用户管理员", {"用户中心": "UC_USER_ADMIN"})
    one = kit.person("甲成员一")
    person = kit[one]
    mine = ui(one, "/me")
    watch(mine, r"返回 401", r"auth/refresh 返回 403")
    page = ui(boss, "/users")
    watch(page)
    page.get_by_placeholder(SEARCH).fill(one)
    expect(row(page, one)).to_have_count(1)
    row_action(page, row(page, one), "重置密码")
    confirm = page.locator(".ant-modal-confirm").filter(has_text=f"重置密码 · {one}")
    button(confirm, "重置").click()
    info = page.locator(".ant-modal-confirm").filter(has_text=f"密码已重置 · {one}")
    expect(info).to_contain_text("只显示这一次")
    temp = info.locator(".uc-once-row").filter(has_text="临时密码").locator(".uc-mono").inner_text()
    temp = temp.strip()
    screens.take(page, "新的临时密码")

    saved = kit.rows(
        "SELECT must_change_password AS must, failed_count, locked_until"
        " FROM uc_user_credential WHERE user_uuid=%(i)s",
        i=person.id,
    )
    assert saved == [{"must": True, "failed_count": 0, "locked_until": None}]
    audits = kit.audits(person.id, "user.reset_password")
    assert len(audits) == 1
    assert temp not in audits[0]["detail"]

    mine.reload()
    mine.wait_for_url(re.compile("/uc-ui/login"))
    fill_sign_in(mine, kit.company.code, person.account, person.password)
    expect(mine.locator(".ant-alert")).to_contain_text("密码错误")
    fill_sign_in(mine, kit.company.code, person.account, temp)
    expect(mine.get_by_role("heading", name="设置新密码")).to_be_visible()
    password = new_password()
    field(mine, "新密码").fill(password)
    field(mine, "确认新密码").fill(password)
    button(mine, "设置并进入").click()
    expect(mine.get_by_role("heading", name="个人资料")).to_be_visible()
    screens.take(mine, "改完能进")


@pytest.mark.case("USR-P04")
def test_usr_p04(kit: Kit, ui, watch, screens) -> None:
    top = kit.dept("总部")
    research = kit.dept("研发部", top.id)
    backend, market = kit.dept("后端组", research.id), kit.dept("市场部", top.id)
    depts = [research, backend, market]

    def make(n: int) -> str:
        made = kit.admin.post(
            f"{UC}/users",
            {
                "name": f"员工{n:02d}{kit.mark}",
                "account": f"p{kit.mark.lower()}.{n:02d}",
                "email": f"p{kit.mark.lower()}.{n:02d}@example.com",
                "phone": f"137{kit.mark[-6:]}{n:02d}",
                "dept_id": depts[n % 3].id,
            },
        )
        return made["user"]["id"]

    with ThreadPoolExecutor(4) as pool:
        ids = list(pool.map(make, range(45)))
    for user_id in ids[:2]:
        kit.admin.post(f"{UC}/users/{user_id}/disable", {"reason": "离职"})

    page = ui(ADMIN, "/users")
    watch(page)
    pick_dept(page, page.locator(".uc-page"), top.name)
    lines = page.locator("tbody tr.ant-table-row")
    expect(segment(page, "全部")).to_contain_text("45")
    seen: list[str] = []
    pages = page.locator(".ant-pagination-item")
    expect(pages.first).to_be_visible()
    for n in range(pages.count()):
        page.locator(f".ant-pagination-item-{n + 1}").click()
        expect(page.locator(f".ant-pagination-item-{n + 1}")).to_have_class(re.compile("active"))
        expect(page.locator(".ant-spin-spinning")).to_have_count(0)
        page.wait_for_load_state("networkidle")
        seen += re.findall(rf"员工\d\d{kit.mark}", "\n".join(lines.all_inner_texts()))
    assert (len(seen), len(set(seen))) == (45, 45)
    screens.take(page, "最后一页")

    search = page.get_by_placeholder(SEARCH)
    for typed, who in (
        ("员工07", f"员工07{kit.mark}"),
        (f"p{kit.mark.lower()}.08", f"员工08{kit.mark}"),
        (f"{kit.mark[-4:]}09", f"员工09{kit.mark}"),
    ):
        search.fill(typed)
        expect(lines).to_have_count(1)
        expect(lines.first).to_contain_text(who)
    search.fill("")
    pick_dept(page, page.locator(".uc-page"), research.name)
    expect(segment(page, "全部")).to_contain_text("30")
    texts = " ".join(lines.all_inner_texts())
    assert market.name not in texts
    pick_dept(page, page.locator(".uc-page"), top.name)
    segment(page, "已停用").click()
    expect(segment(page, "已停用")).to_contain_text("2")
    expect(lines).to_have_count(2)
    assert all("已停用" in t for t in lines.all_inner_texts())
    screens.take(page, "已停用的两个")
    segment(page, "全部").click()
    search.fill("没有这个人")
    expect(page.locator(".ant-empty")).to_be_visible()
    expect(page.locator(".ant-spin-spinning")).to_have_count(0)
    screens.take(page, "搜不到")
    assert "没有符合条件" in page.locator(".ant-empty").inner_text()


@pytest.mark.case("USR-P05")
def test_usr_p05(kit: Kit, ui, watch, screens) -> None:
    boss = kit.person("甲用户管理员", {"用户中心": "UC_USER_ADMIN"})
    one = kit.person("甲成员一", phone="13900000005")
    renamed = kit.named("改过名")
    first, second = ui(ADMIN, f"/users/{kit[one].id}"), ui(boss, f"/users/{kit[one].id}")
    watch(first)
    watch(second, r"PATCH .*/users/.* 返回 409")
    for page in (first, second):
        button(page, "编辑").click()
        expect(field(dialog(page, "编辑用户"), "姓名")).to_have_value(one)
        expect(field(dialog(page, "编辑用户"), "手机")).to_have_value("13900000005")
    field(dialog(first, "编辑用户"), "姓名").fill(renamed)
    button(dialog(first, "编辑用户"), "保存").click()
    toast(first, "已保存")
    field(dialog(second, "编辑用户"), "手机").fill("13900000006")
    button(dialog(second, "编辑用户"), "保存").click()
    toast(second, "已被他人修改，请刷新后重试")
    screens.take(second, "后保存的人")
    users = kit.rows("SELECT name, phone FROM uc_user WHERE uuid=%(i)s", i=kit[one].id)
    assert users == [{"name": renamed, "phone": "13900000005"}]
