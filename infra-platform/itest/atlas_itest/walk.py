from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from playwright.sync_api import Error, Page, expect

from .browser import PageProblems, Screens
from .language import WORDS

PHONE = {"width": 390, "height": 844}
SLOW_S = 6
BUSY = ".ant-spin-spinning, .ant-skeleton-active, .ant-table-wrapper .ant-spin-dot, .rp-spin"
MAKE = re.compile(r"^\s*(\S\s+)?(创\s*建|新\s*建|添\s*加|接\s*入|登\s*记|上\s*传|申\s*请)")
ODD = re.compile(r"undefined|\bNaN\b|\[object Object\]|Invalid Date|\bnull\b")
OUTSIDE = """() => {
  const out = [], wide = innerWidth + 1
  const root = document.scrollingElement
  if (root.scrollWidth > wide) out.push(`整页能左右滑，宽 ${root.scrollWidth}`)
  for (const el of document.querySelectorAll('h1, h2, button, input, textarea, .ant-btn')) {
    const r = el.getBoundingClientRect()
    if (!r.width || (r.right <= wide && r.left >= -1)) continue
    let p = el.parentElement, reachable = false
    while (p) {
      const how = getComputedStyle(p).overflowX
      if (/(auto|scroll)/.test(how) && p.scrollWidth > p.clientWidth) reachable = true
      p = p.parentElement
    }
    if (reachable) continue
    const name = (el.innerText || el.placeholder || '').slice(0, 20)
    out.push(`${el.tagName} ${name} 超出 ${Math.round(r.right - innerWidth)}px`)
  }
  return out
}"""


def quiet(page: Page, limit_s: float = 20) -> None:
    expect(page.locator("body")).to_have_text(re.compile(r"\S"), timeout=limit_s * 1000)
    page.wait_for_timeout(300)
    expect(page.locator(f":is({BUSY}):visible")).to_have_count(0, timeout=limit_s * 1000)


@dataclass
class Walk:
    page: Page
    screens: Screens
    url: str
    wrong: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.seen = PageProblems(self.page)

    def note(self, where: str, what: str) -> None:
        self.wrong.append(f"{where}：{what}")

    def look(self, where: str) -> None:
        text = self.page.locator("body").inner_text()
        if len(text.strip()) < 20:
            self.note(where, "页面是空的")
        for odd in sorted(set(ODD.findall(text))):
            self.note(where, f"出现了 {odd}")
        for line in WORDS.left(text) if WORDS else ():
            self.note(where, f"还是中文：{line}")
        for out in self.page.evaluate(OUTSIDE):
            self.note(where, out)
        for problem in self.seen.take():
            self.note(where, problem)
        self.screens.take(self.page, where)

    def visit(self, where: str, path: str, then: Callable[[], None] | None = None) -> None:
        started = time.monotonic()
        try:
            self.page.goto(f"{self.url}{path}")
            quiet(self.page)
        except (AssertionError, Error) as error:
            self.note(where, f"打不开或一直在转圈：{str(error).splitlines()[0]}")
        spent = time.monotonic() - started
        if spent > SLOW_S:
            self.note(where, f"用了 {spent:.1f} 秒")
        self.look(where)
        if then:
            then()

    def tabs(self, where: str) -> None:
        names = self.page.locator("[role='tab']:visible").all_inner_texts()
        for name in names:
            label = re.sub(r"\s*\d+$", "", name.strip())
            if not label:
                continue
            found = self.page.locator("[role='tab']:visible").filter(has_text=label)
            if not found.count():
                self.visit(where, self.page.url.removeprefix(self.url))
            if not found.count():
                continue
            found.first.click()
            try:
                quiet(self.page)
            except AssertionError:
                self.note(f"{where} {label}", "一直在转圈")
            self.look(f"{where}-{label}")

    def makers(self, where: str) -> None:
        count = self.page.locator("button:visible").filter(has_text=MAKE).count()
        before = self.page.url
        for at in range(min(count, 4)):
            found = self.page.locator("button:visible").filter(has_text=MAKE).nth(at)
            if not found.count() or found.is_disabled():
                continue
            name = found.inner_text().strip()
            found.click()
            self.page.wait_for_timeout(600)
            box = self.page.locator(".ant-modal-wrap:visible, .ant-drawer-open .ant-drawer-content")
            if not box.count():
                self.page.keyboard.press("Escape")
                if self.page.url != before:
                    self.page.goto(before)
                    quiet(self.page)
                continue
            quiet(self.page)
            self.look(f"{where}-{name}")
            close = box.last.locator(".ant-modal-close, .ant-drawer-close").first
            close.click()
            self.page.wait_for_timeout(500)
            if self.page.locator(".ant-modal-wrap:visible").count():
                self.note(where, f"「{name}」的弹窗关不掉")

    def all(self, pages: Mapping[str, str], deep: bool = True) -> list[str]:
        for where, path in pages.items():
            self.visit(where, path)
            if deep:
                self.tabs(where)
                self.makers(where)
        return self.wrong
