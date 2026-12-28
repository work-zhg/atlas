from __future__ import annotations

import base64
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import button
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.inside import Answer, post_inside
from atlas_itest.kit import until
from atlas_itest.plugin import Companies
from atlas_itest.walk import quiet
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

UI = "/kms-ui"
KMS = "/kms/v1"
UC = "/uc/api/v1"
DATABASE = "atlas_kms"
SERVICE = "http://atlas-kms.atlas-system.svc.cluster.local:8110/v1"
TEST_KEY = "itest.page1227"
APP, OTHER = "itest", "itest-two"
SECRET = "集成测试的一段内容"
EDITOR, AUDITOR = "平台编辑员", "平台审计员"
FIRST = "KEY-P01"


@pytest.fixture
def ui(console: Callable[..., Page]) -> Callable[[str], Page]:
    def get(path: str) -> Page:
        page = console(f"{UI}{path}")
        quiet(page)
        return page

    return get


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    def later(item: pytest.Item) -> bool:
        marker = item.get_closest_marker("case")
        return not marker or marker.args[0] != FIRST

    items.sort(key=later)


@pytest.fixture
def ui_as(page_as: Callable[..., Page], companies: Companies) -> Callable[[str, str], Page]:
    def get(who: str, path: str) -> Page:
        page = page_as(companies["platform"], who, f"{UI}{path}")
        quiet(page)
        return page

    return get


@dataclass
class TestKey:
    __test__ = False
    id: str
    code: str
    ops: Api
    config: Config
    db: Database
    began: datetime

    def call(self, path: str, body: dict[str, Any], app: str = APP, **more: str) -> Answer:
        headers = {"X-Caller-App": app, **{k.replace("_", "-"): v for k, v in more.items()}}
        return post_inside(self.config, f"{SERVICE}/{path}", body, headers)

    def encrypt(self, app: str = APP) -> Answer:
        plain = base64.b64encode(SECRET.encode()).decode()
        return self.call("encrypt", {"key": self.code, "plaintext": plain}, app)

    def decrypt(self, sealed: str, app: str = APP, **more: str) -> Answer:
        return self.call("decrypt", {"ciphertext": sealed}, app, **more)

    def now(self) -> dict[str, Any]:
        return self.ops.get(f"{KMS}/keys/{self.id}")

    def does(self, what: str, body: dict[str, Any] | None = None) -> None:
        self.ops.post(f"{KMS}/keys/{self.id}/{what}", body)

    def allow(self, callers: dict[str, list[str]]) -> None:
        self.ops.put(f"{KMS}/keys/{self.id}/callers", {"callers": callers})

    def rows(self, query: str, **params: Any) -> list[dict[str, Any]]:
        return self.db.rows(DATABASE, query, k=self.id, t=self.began, **params)

    def audits(self, *actions: str) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT action, outcome, reason, version, caller_code, request_id, params"
            " FROM kms_audit_event WHERE key_uuid = %(k)s AND created_at >= %(t)s"
            " AND action = ANY(%(a)s) ORDER BY id",
            a=list(actions),
        )


def opened_text(answer: Answer) -> str:
    assert answer.status == 200, answer
    return base64.b64decode(answer.body["plaintext"]).decode()


@pytest.fixture
def find_key(ops: Api, config: Config, db: Database) -> Callable[[], TestKey | None]:
    (now,) = db.rows(DATABASE, "SELECT now() AS at")

    def find() -> TestKey | None:
        items = ops.get(f"{KMS}/keys")["items"]
        found = [k["id"] for k in items if k["code"] == TEST_KEY]
        return TestKey(found[0], TEST_KEY, ops, config, db, now["at"]) if found else None

    return find


@pytest.fixture
def key(find_key: Callable[[], TestKey | None]) -> TestKey:
    found = find_key()
    if found is None:
        pytest.fail(f"还没有测试密钥 {TEST_KEY}，先跑 {FIRST}")
    if found.now()["status"] == "disabled":
        found.does("enable")
    return found


@pytest.fixture
def editor(key: TestKey, companies: Companies, api_as: Callable[..., Api]) -> str:
    company = companies["platform"]
    person = company.people[EDITOR]
    listed = key.ops.get(f"{UC}/data", scope="all", data_code="KmsKey", q=key.code)
    (data,) = [d for d in listed["items"] if d["data_id"] == key.id]
    api = api_as(company, EDITOR)

    def allowed() -> bool:
        return api.status("GET", f"{KMS}/keys/{key.id}") == 200

    if not allowed():
        subjects = [{"type": "user", "id": person.id}]
        body = {"level": "WRITE", "subjects": subjects, "include_sub": False}
        key.ops.post(f"{UC}/data/{data['id']}/acl", body)
        until(allowed, 90, 5)
    return EDITOR


def line(page: Page, text: str) -> Locator:
    rows = page.locator(".ant-tabs-tabpane-active tbody tr.ant-table-row")
    return rows.filter(has=page.get_by_text(text, exact=True))


def drawer(page: Page, title: str) -> Locator:
    found = page.locator(".ant-drawer-open").filter(has_text=title).last
    expect(found).to_be_visible()
    quiet(page)
    return found


def shut(page: Page) -> None:
    page.locator(".ant-drawer-open .ant-drawer-close").last.click()
    expect(page.locator(".ant-drawer-open")).to_have_count(0)


def more(page: Page, name: str) -> None:
    head = page.locator("main")
    head.get_by_role("button", name="更多操作").first.click()
    popup = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    popup.get_by_role("menuitem", name=name).click()


def asked(page: Page, title: str) -> Locator:
    found = page.locator(".ant-modal-confirm").filter(has_text=title)
    expect(found).to_be_visible()
    page.wait_for_timeout(300)
    return found


__all__ = ["DATABASE", "KMS", "UI", "button", "drawer", "more", "shut"]
