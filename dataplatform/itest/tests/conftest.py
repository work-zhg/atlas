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
from atlas_itest.walk import quiet
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

UI = "/dataplatform-ops-ui/runs"
PROXY = "/opscenter/api/systems/dataplatform/proxy/pipeline"
DATABASE = "atlas_dataplatform"
REPORT = "/report/v1"
SYNC, DETAIL, USAGE = "模型调用", "模型调用明细", "模型用量日汇总"
CHAIN = (SYNC, DETAIL, USAGE)
TOTALS = ("call_count", "input_tokens", "output_tokens", "cost")
OVER = {"succeeded", "failed", "cancelled"}
BEIJING = timedelta(hours=8)
BUSY_S = 600
NOWHERE = "itest-nowhere.invalid"

Totals = dict[str, tuple[int, ...]]


def yesterday() -> date:
    return (datetime.now(UTC) + BEIJING).date() - timedelta(days=1)


@dataclass
class Pipe:
    ops: Api
    db: Database
    cluster: Cluster
    dataset: str

    def rows(self, query: str, **params: Any) -> list[dict[str, Any]]:
        return self.db.rows(DATABASE, query, **params)

    def batch(self, day: date, kind: str = "daily") -> str:
        found = self.ops.get(f"{PROXY}/batches", kind=kind, limit=100)["data"]
        return next(b["batch_uuid"] for b in found if b["biz_date"] == f"{day}")

    def runs(self, batch: str) -> dict[str, dict[str, Any]]:
        return {r["title"]: r for r in self.ops.get(f"{PROXY}/batches/{batch}")["runs"]}

    def run(self, run_uuid: str) -> dict[str, Any]:
        return self.ops.get(f"{PROXY}/runs/{run_uuid}")

    def reported(self) -> Totals:
        out: dict[str, list[int]] = {}
        for column in TOTALS:
            body = {"dataset": self.dataset, "expr": f"SUM({column})", "by": "biz_date"}
            got = self.ops.post(f"{REPORT}/query/trial", body)
            assert got["ok"], got
            for day, value in got["groups"]:
                out.setdefault(day, []).append(round(float(value or 0)))
        return {day: tuple(values) for day, values in out.items()}

    def calls(self, day: date) -> int:
        body = {"dataset": self.dataset, "expr": "SUM(call_count)", "by": "biz_date"}
        got = self.ops.post(f"{REPORT}/query/trial", body)
        assert got["ok"], got
        return dict(got["groups"]).get(f"{day}", 0)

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
    listed = ops.get(f"{REPORT}/datasets")["items"]
    found = next(d for d in listed if d["table"] == "dws_model_usage_day")
    return Pipe(ops, db, cluster, found["dataset_uuid"])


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
