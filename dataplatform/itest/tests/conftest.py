from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import button
from atlas_itest.cluster import Cluster
from atlas_itest.db import Database
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

UI = "/dataplatform-ops-ui/runs"
PROXY = "/opscenter/api/systems/dataplatform/proxy/pipeline"
DATABASE = "atlas_dataplatform"
REPORT = "/report/v1"
SYNC, DETAIL, USAGE = "模型调用", "模型调用明细", "模型用量日汇总"
TENANTS = "各企业用量日汇总"
CHAIN = (SYNC, DETAIL, USAGE, TENANTS)
TOTALS = ("call_count", "input_tokens", "output_tokens", "cost")
OVER = {"succeeded", "failed", "cancelled"}
BEIJING = timedelta(hours=8)
BUSY_S = 600
SOON_S = 600
ATLAS = "/atlas/v1"
MINE, EVERYONE = "dws_model_usage_day", "dws_tenant_usage_day"
NOWHERE = "itest-nowhere.invalid"

Totals = dict[str, tuple[int, ...]]


def today() -> date:
    return (datetime.now(UTC) + BEIJING).date()


def yesterday() -> date:
    return today() - timedelta(days=1)


def talk(api: Api) -> datetime:
    agent = api.get(f"{ATLAS}/agents/default")["id"]
    thread = api.post(f"{ATLAS}/threads", {"agent_id": agent})["id"]
    body = {"content": [{"type": "text", "text": "只回答两个字：收到"}], "approval_mode": "auto"}
    run = api.post(f"{ATLAS}/threads/{thread}/runs", body)["run_id"]

    def ended() -> str:
        found = api.get(f"{ATLAS}/runs/{run}")["status"]
        return found if found in ("succeeded", "failed", "cancelled") else ""

    until(lambda: bool(ended()), 300, 2)
    assert ended() == "succeeded"
    return datetime.now(UTC)


def let_see_views(admin: Api, person_id: str) -> None:
    (views,) = [t["id"] for t in admin.get("/uc/api/v1/data-types") if t["code"] == "DataView"]
    subjects = [{"type": "user", "id": person_id}]
    body = {"level": "READ", "subjects": subjects, "include_sub": False}
    admin.post(f"/uc/api/v1/data-types/{views}/acl", body)


def asked(api: Api, sql: str) -> list[dict[str, Any]]:
    got = api.post(f"{REPORT}/datasets/run", {"origin": "view", "query": sql})
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, row, strict=True)) for row in got["rows"]]


@dataclass
class Pipe:
    ops: Api
    db: Database
    cluster: Cluster

    def rows(self, query: str, **params: Any) -> list[dict[str, Any]]:
        return self.db.rows(DATABASE, query, **params)

    def batch(self, day: date, kind: str = "daily") -> str:
        return next(b["batch_uuid"] for b in self.batches(kind) if b["biz_date"] == f"{day}")

    def batches(self, kind: str) -> list[dict[str, Any]]:
        return self.ops.get(f"{PROXY}/batches", kind=kind, limit=100)["data"]

    def runs(self, batch: str) -> dict[str, dict[str, Any]]:
        return {r["title"]: r for r in self.ops.get(f"{PROXY}/batches/{batch}")["runs"]}

    def run(self, run_uuid: str) -> dict[str, Any]:
        return self.ops.get(f"{PROXY}/runs/{run_uuid}")

    def summed(self) -> Totals:
        sums = ", ".join(f"SUM({column}) AS {column}" for column in TOTALS)
        found = asked(
            self.ops,
            f"SELECT biz_date, {sums} FROM {EVERYONE}"
            " WHERE biz_date >= DATE_SUB(CURDATE(), INTERVAL 60 DAY) GROUP BY biz_date",
        )
        return {
            str(f["biz_date"])[:10]: tuple(round(float(f[c] or 0)) for c in TOTALS) for f in found
        }

    def reported(self) -> Totals:
        return {day: totals for day, totals in self.summed().items() if day < f"{today()}"}

    def calls(self, day: date) -> int:
        return self.summed().get(f"{day}", (0,))[0]

    def counted(self, day: date) -> dict[str, tuple[int, ...]]:
        start = datetime(day.year, day.month, day.day, tzinfo=UTC) - BEIJING
        found = self.db.rows(
            "atlas_modelgateway",
            "SELECT tenant_uuid::text AS t, count(*) AS n, sum(input_tokens) AS i,"
            " sum(output_tokens) AS o, sum(cost) AS c FROM gw_model_call"
            " WHERE started_at >= %(a)s AND started_at < %(b)s GROUP BY 1",
            a=start,
            b=start + timedelta(days=1),
        )
        return {f["t"]: tuple(round(float(f[k] or 0)) for k in ("n", "i", "o", "c")) for f in found}

    def checked(self, run_uuid: str) -> list[str]:
        run = self.run(run_uuid)
        last = [c for c in run["checks"] if c["attempt_no"] == run["attempt_no"]]
        assert last and all(c["passed"] for c in last), last
        return [c["message"] for c in last if c["code"] in ("total", "row_count")]

    def follow(
        self, batch: str, day: date, titles: tuple[str, ...] = CHAIN, limit_s: float = BUSY_S
    ) -> tuple[dict[str, list[str]], set[int]]:
        went: dict[str, list[str]] = {t: [] for t in titles}
        calls: set[int] = set()
        began = time.monotonic()
        while time.monotonic() - began < limit_s:
            runs = self.runs(batch)
            for title in titles:
                now = runs[title]["status"]
                if went[title][-1:] != [now]:
                    went[title].append(now)
            calls.add(self.calls(day))
            if all(runs[t]["status"] in OVER for t in titles):
                return went, calls
            time.sleep(1)
        raise AssertionError(f"{limit_s:.0f} 秒没有跑完：{went}")

    def pods(self) -> list[str]:
        found = self.cluster.kubectl("get pods -A -l app=atlas-sync -o name")
        return found.split()

    @contextmanager
    def misplaced(self, source: str) -> Iterator[None]:
        (kept,) = self.rows("SELECT code FROM dp_source WHERE code = %(c)s", c=source)
        assert re.fullmatch(r"[a-z]+", kept["code"])
        where = f"WHERE code = '{source}'"
        host = self._psql(f"SELECT host FROM dp_source {where}")
        assert re.fullmatch(r"[\w.-]+", host), host
        try:
            self._psql(f"UPDATE dp_source SET host = '{NOWHERE}' {where}")
            yield
        finally:
            self._psql(f"UPDATE dp_source SET host = '{host}' {where}")
            assert self._psql(f"SELECT host FROM dp_source {where}") == host

    def _psql(self, statement: str) -> str:
        return self.cluster.psql(DATABASE, statement)


@pytest.fixture
def pipe(ops: Api, db: Database, cluster: Cluster) -> Pipe:
    return Pipe(ops, db, cluster)


def task(box: Locator, title: str) -> Locator:
    name = re.compile(rf"^\s*{re.escape(title)}\s*(ods|dwd|dws|dim)_")
    return box.locator("tbody tr.ant-table-row").filter(has_text=name)


def rerun(page: Page, title: str) -> None:
    button(task(drawer(page), title), "重新执行").click()
    ask = page.locator(".ant-modal-confirm").last
    expect(ask).to_contain_text(f"重新执行「{title}」？")
    expect(ask).to_contain_text("执行成功并通过校验后更新报表数据")
    expect(ask.get_by_role("checkbox")).to_be_checked()
    button(ask, "执行").click()
    expect(page.get_by_text("已提交执行")).to_be_visible()


@pytest.fixture
def ui(console: Callable[..., Page]) -> Callable[..., Page]:
    def get(query: str = "") -> Page:
        page = console(f"{UI}{query}")
        quiet(page)
        return page

    return get


def drawer(page: Page) -> Locator:
    found = page.locator(".ant-drawer-open").last
    expect(found).to_be_visible()
    quiet(page)
    page.wait_for_timeout(400)
    return found


def shut(page: Page) -> None:
    page.locator(".ant-drawer-open .ant-drawer-close").last.click()
    expect(page.locator(".ant-drawer-open")).to_have_count(0)


def panel(page: Page, name: str) -> Locator:
    page.locator("main").get_by_role("button", name="更多操作").first.click()
    popup = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    popup.get_by_role("menuitem", name=name).click()
    return drawer(page)
