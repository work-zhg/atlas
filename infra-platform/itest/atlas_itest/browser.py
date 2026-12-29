from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path

from playwright.sync_api import (
    BrowserContext,
    ConsoleMessage,
    Error,
    Locator,
    Page,
    Response,
    Route,
    expect,
)

from .company import Person
from .language import LANGUAGE, WORDS


class PageProblems:
    def __init__(self, page: Page) -> None:
        self.found: list[str] = []
        page.on("pageerror", lambda e: self.found.append(f"页面脚本出错：{e}"))
        page.on("console", self._console)
        page.on("response", self._response)

    def _console(self, message: ConsoleMessage) -> None:
        if message.type == "error" and "Failed to load resource" not in message.text:
            self.found.append(f"控制台报错：{message.text[:300]}")

    def _response(self, response: Response) -> None:
        if response.status >= 400:
            request = response.request
            self.found.append(f"请求失败：{request.method} {response.url} 返回 {response.status}")

    def take(self) -> list[str]:
        found, self.found[:] = list(self.found), []
        return found


class Screens:
    def __init__(self, folder: Path, case_id: str) -> None:
        self._folder = folder
        self._case_id = case_id
        self._count = 0

    def take(self, page: Page, what: str) -> None:
        self._count += 1
        self._folder.mkdir(parents=True, exist_ok=True)
        name = f"{self._case_id}-{self._count:02d}-{what}.png"
        page.screenshot(path=str(self._folder / name))


class StaticCache:
    pattern = re.compile(r"/_next/static/.+\.(js|css|woff2)$")

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def serve(self, route: Route) -> None:
        url = route.request.url
        kept = self._folder / f"{sha256(url.encode()).hexdigest()}{Path(url).suffix}"
        if not kept.exists():
            try:
                response = route.fetch()
            except Error:
                route.abort()
                return
            if response.status != 200:
                route.fulfill(response=response)
                return
            fresh = kept.with_suffix(f".{id(route)}")
            fresh.write_bytes(response.body())
            fresh.replace(kept)
        kinds = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}
        route.fulfill(path=kept, content_type=kinds[kept.suffix])


def button(scope: Page | Locator, name: str) -> Locator:
    spaced = r"\s*".join(re.escape(c) for c in name)
    return scope.get_by_role("button", name=re.compile(f"^{spaced}$"))


def fill_sign_in(page: Page, tenant: str, account: str, password: str) -> None:
    code = page.get_by_label("企业代码", exact=True)
    expect(code.or_(page.get_by_text("更换", exact=True))).to_be_visible()
    if code.count():
        code.fill(tenant)
    page.get_by_label("账号", exact=True).fill(account)
    page.get_by_label("密码", exact=True).fill(password)
    button(page, "登录").click()


def sign_in_page(context: BrowserContext, url: str, tenant: str, person: Person) -> Page:
    page = context.new_page()
    page.goto(url)
    expect(page).to_have_url(re.compile(r"/uc-ui/login"))
    page.wait_for_load_state("networkidle")
    fill_sign_in(page, tenant, person.account, person.password)
    expect(page).not_to_have_url(re.compile(r"/uc-ui/login"))
    if WORDS:
        context.add_cookies([{"name": "uc_locale", "value": LANGUAGE, "url": url}])
        page.goto(url)
    elif not page.url.startswith(url):
        page.goto(url)
    return page


def field(scope: Page | Locator, label: str) -> Locator:
    root = scope if isinstance(scope, Page) else scope.page
    title = root.locator(".ant-form-item-label").get_by_text(label, exact=True)
    item = scope.locator(".ant-form-item").filter(has=title)
    return item.locator("input, textarea").first


def toast(page: Page, text: str | re.Pattern[str]) -> None:
    expect(page.locator(".ant-message-notice").filter(has_text=text).first).to_be_visible()


SCROLLS = 25


def choose(page: Page, box: Locator, option: str, typed: str = "") -> None:
    box.click()
    if typed:
        page.keyboard.type(typed)
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    wanted = popup.locator(".ant-select-item-option, .ant-select-tree-title").filter(
        has_text=option
    )
    for _ in range(SCROLLS):
        page.wait_for_timeout(300)
        if wanted.count():
            break
        holder = popup.locator(".rc-virtual-list-holder")
        if holder.count():
            holder.evaluate("e => { e.scrollTop += 180 }")
    wanted.first.click()


def labelled(page: Page, label: str) -> Locator:
    return page.locator(".ant-select").filter(has=page.get_by_role("combobox", name=label))


def pick(page: Page, label: str, option: str, typed: str = "") -> None:
    choose(page, labelled(page, label), option, typed)


def options(page: Page, label: str) -> list[str]:
    labelled(page, label).click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    lines = popup.locator(".ant-select-item-option")
    expect(lines.first).to_be_visible()
    found: list[str] = []
    for _ in range(12):
        found += [t for t in lines.all_inner_texts() if t not in found]
        popup.locator(".rc-virtual-list-holder").evaluate("e => { e.scrollTop += 150 }")
        page.wait_for_timeout(100)
    page.keyboard.press("Escape")
    return found


def search(page: Page, placeholder: str, text: str) -> None:
    page.get_by_placeholder(placeholder).fill(text)
    page.wait_for_timeout(500)
    page.wait_for_load_state("networkidle")


def dialog(page: Page, title: str | re.Pattern[str]) -> Locator:
    return page.get_by_role("dialog").filter(has_text=title).last


def row(scope: Page | Locator, text: str | re.Pattern[str]) -> Locator:
    return scope.locator("tbody tr.ant-table-row").filter(has_text=text)


def row_action(page: Page, line: Locator, name: str) -> None:
    direct = button(line, name)
    if direct.count():
        direct.click()
        return
    line.get_by_role("button", name="更多操作").click()
    menu_item(page, name).click()


def menu_item(page: Page, name: str | re.Pattern[str]) -> Locator:
    popup = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    return popup.get_by_role("menuitem", name=name)
