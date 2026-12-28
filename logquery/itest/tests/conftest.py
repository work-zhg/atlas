from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import pytest
from atlas_itest.api import Api, ApiError
from atlas_itest.browser import Screens, button
from atlas_itest.company import Company
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

UI = "/logquery-ops-ui/search"
LOGS = "/opscenter/api/systems/logquery/proxy/logs"
ATLAS = "/atlas/v1"
ARRIVE_S = 120
HIDE = "[class*='message'], .ops-json, .ant-drawer pre { filter: blur(7px) !important }"


@dataclass
class Logs:
    config: Config
    api: Api
    db: Database
    screens: Screens
    began: datetime

    def search(self, last_min: float = 60, **more: Any) -> dict[str, Any]:
        now = datetime.now(UTC)
        span = {"start": (now - timedelta(minutes=last_min)).isoformat(), "end": now.isoformat()}
        return self.api.get(f"{LOGS}/search", **(span | more))

    def answers(self) -> bool:
        try:
            self.search(last_min=5)
        except ApiError:
            return False
        return True

    def arrived(
        self, request_id: str, *services: str, limit_s: float = ARRIVE_S
    ) -> list[dict[str, Any]]:
        def all_here() -> bool:
            found = self.search(request_id=request_id)["data"]
            return set(services) <= {line["service"] for line in found}

        print(f"日志 {until(all_here, limit_s, 5):.0f} 秒后查得到")
        return self.search(request_id=request_id)["data"]

    def url(self, **params: str) -> str:
        return f"{self.config.base_url}{UI}?{urlencode(params)}"

    def records(self) -> list[dict[str, Any]]:
        return self.db.rows(
            "atlas_logquery",
            "SELECT operator_name, request_id, text, service, level, rows FROM lq_query_record"
            " WHERE created_at >= %(t)s ORDER BY id DESC",
            t=self.began,
        )

    def raw(self, app: str, level: str, start: datetime, end: datetime) -> int:
        command = (
            "export KUBECONFIG=/etc/kubernetes/admin.conf; kubectl -n atlas-system logs"
            f" -l app={app} --tail=-1 --since-time={start:%Y-%m-%dT%H:%M:%SZ} 2>/dev/null"
            f' | grep \'"level": *"{level}"\' || true'
        )
        out = subprocess.run(
            [self.config.server_shell, command], capture_output=True, text=True, check=True
        ).stdout
        times = [json.loads(line)["ts"] for line in out.splitlines() if line.startswith("{")]
        return sum(start <= datetime.fromisoformat(t) < end for t in times)

    def shot(self, page: Page, what: str) -> None:
        page.add_style_tag(content=HIDE)
        self.screens.take(page, what)


@pytest.fixture
def logs(config: Config, ops: Api, db: Database, screens: Screens) -> Logs:
    (now,) = db.rows("atlas_logquery", "SELECT now() AS at")
    return Logs(config, ops, db, screens, now["at"])


@pytest.fixture
def open_logs(console: Callable[..., Page]) -> Callable[..., Page]:
    def get() -> Page:
        page = console(UI)
        quiet(page)
        return page

    return get


@pytest.fixture
def on_duty(config: Config, page_as: Callable[[Company, str, str], Page]) -> Callable[..., Page]:
    staff = Company.load(config.company_file("platform"))

    def get() -> Page:
        page = page_as(staff, "平台值班员", UI)
        quiet(page)
        return page

    return get


def lines(page: Page) -> Locator:
    return page.locator("main tbody tr.ant-table-row")


def shown(page: Page) -> int:
    total = page.locator("main .ant-pagination-total-text")
    return int(re.sub(r"\D", "", total.inner_text())) if total.count() else lines(page).count()


def query(page: Page, text: str = "") -> None:
    box = page.get_by_placeholder("请求 ID 或关键词")
    box.fill(text)
    button(page, "查询").click()
    page.wait_for_timeout(700)
    quiet(page)


def span(page: Page) -> str:
    box = page.locator(".ant-select").filter(has=page.get_by_role("combobox", name="时间范围"))
    return box.inner_text().strip()


def drawer(page: Page) -> Locator:
    found = page.locator(".ant-drawer-open").last
    expect(found).to_be_visible()
    return found
