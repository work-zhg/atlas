from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.db import Database
from atlas_itest.walk import quiet
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

UI = "/monitoring-ops-ui"
PROXY = "/opscenter/api/systems/monitoring/proxy/monitoring"
DATABASE = "atlas_monitoring"


@dataclass
class Rules:
    api: Api
    db: Database
    began: datetime
    mark: str
    names: list[str] = field(default_factory=list)

    def named(self, what: str) -> str:
        name = f"集成测试{what}{self.mark}"
        self.names.append(name)
        return name

    def rows(self, name: str) -> list[dict[str, Any]]:
        return self.db.rows(
            DATABASE,
            "SELECT config_uuid::text AS id, state, live_version FROM mon_config"
            " WHERE name = %(n)s",
            n=name,
        )

    def releases(self) -> list[dict[str, Any]]:
        return self.db.rows(
            DATABASE, "SELECT id FROM mon_release WHERE created_at >= %(t)s", t=self.began
        )

    def clean(self) -> None:
        for name in self.names:
            for row in self.rows(name):
                if row["state"] == "on":
                    self.api.post(f"{PROXY}/configs/{row['id']}/disable")
                self.api.delete(f"{PROXY}/configs/{row['id']}")


@pytest.fixture
def rules(ops: Api, db: Database, run_mark: str) -> Iterator[Rules]:
    (now,) = db.rows(DATABASE, "SELECT now() AS at")
    made = Rules(ops, db, now["at"], run_mark)
    yield made
    made.clean()


@pytest.fixture
def ui(console: Callable[..., Page]) -> Callable[[str], Page]:
    def get(path: str) -> Page:
        page = console(f"{UI}{path}")
        quiet(page)
        return page

    return get


def drawer(page: Page) -> Locator:
    found = page.locator(".ant-drawer-open").last
    expect(found).to_be_visible()
    quiet(page)
    return found


def shut(page: Page) -> None:
    page.locator(".ant-drawer-open .ant-drawer-close").last.click()
    expect(page.locator(".ant-drawer-open")).to_have_count(0)


def switch(page: Page, name: str) -> None:
    page.locator(".ant-segmented-item").filter(has_text=name).click()
    page.wait_for_timeout(500)
    quiet(page)
