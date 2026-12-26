from __future__ import annotations

from pathlib import Path

from playwright.sync_api import BrowserContext, ConsoleMessage, Page, Response

from .company import Person


class PageProblems:
    def __init__(self, page: Page) -> None:
        self.found: list[str] = []
        page.on("pageerror", lambda e: self.found.append(f"页面脚本出错：{e}"))
        page.on("console", self._console)
        page.on("response", self._response)

    def _console(self, message: ConsoleMessage) -> None:
        if message.type == "error":
            self.found.append(f"控制台报错：{message.text}")

    def _response(self, response: Response) -> None:
        if response.status >= 400:
            request = response.request
            self.found.append(f"请求失败：{request.method} {response.url} 返回 {response.status}")


class Screens:
    def __init__(self, page: Page, folder: Path, case_id: str) -> None:
        self._page = page
        self._folder = folder
        self._case_id = case_id
        self._count = 0

    def take(self, what: str) -> None:
        self._count += 1
        self._folder.mkdir(parents=True, exist_ok=True)
        name = f"{self._case_id}-{self._count:02d}-{what}.png"
        self._page.screenshot(path=str(self._folder / name))


def sign_in_page(context: BrowserContext, url: str, tenant: str, person: Person) -> Page:
    page = context.new_page()
    page.goto(url)
    page.get_by_label("企业代码").fill(tenant)
    page.get_by_label("账号", exact=True).fill(person.account)
    page.get_by_label("密码", exact=True).fill(person.password)
    page.get_by_role("button", name="登 录").or_(page.get_by_role("button", name="登录")).click()
    page.wait_for_url(f"{url}**")
    return page
