from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.cluster import Cluster
from atlas_itest.company import Company
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.kit import Kit
from playwright.sync_api import Locator, Page
from warehouse import DATABASE, HOST, Warehouse, reachable

pytest_plugins = ["atlas_itest.plugin"]

ADMIN = "甲管理员"
MANAGER = {"report": "REPORT_ADMIN"}
API = "/report/v1"
UI = "/report-ui"
DATA_CODE = "ReportDataset"
SOURCE = "平台数据"
SMALL = "data_freshness"
USAGE = "dws_model_usage_day"
COUNT = "表数"


@dataclass
class Lab(Kit):
    sign_in: Callable[[str], Api] = field(default=lambda _who: None)  # type: ignore[assignment,return-value]
    sources: list[tuple[str, str]] = field(default_factory=list)

    def api(self, who: str) -> Api:
        return self.sign_in(who)

    def source(self, who: str) -> str:
        found = self.api(who).get(f"{API}/connections")
        return next(c["conn_uuid"] for c in found if c["name"] == SOURCE)

    def dataset(
        self,
        who: str,
        what: str,
        visibility: str = "public",
        table: str = SMALL,
        conn: str | None = None,
        time_field: str = "biz_date",
    ) -> dict[str, Any]:
        api = self.api(who)
        body = {
            "conn_uuid": conn or self.source(who),
            "table": table,
            "name": self.named(what),
            "visibility": visibility,
            "time_field": time_field,
            "time_grain": "day",
        }
        made = api.post(f"{API}/datasets", body)
        return self.metric(who, made, COUNT, "COUNT(*)")

    def connect(
        self, who: str, what: str, password: str, account: str = "reader", **limits: int
    ) -> dict[str, Any]:
        body = {
            "name": self.named(what),
            "kind": "postgresql",
            "host": HOST,
            "port": 5432,
            "database": DATABASE,
            "schema": "public",
            "ssl_mode": "disable",
            "account": account,
            "password": password,
            **limits,
        }
        made = self.api(who).post(f"{API}/connections", body)["connection"]
        self.sources.append((who, made["conn_uuid"]))
        return made

    def tidy(self) -> None:
        for who, conn in self.sources:
            api = self.api(who)
            for dataset in api.get(f"{API}/datasets", conn=conn, size=100)["items"]:
                path = f"{API}/datasets/{dataset['dataset_uuid']}"
                used = api.get(f"{path}/usage", size=100)["items"]
                for board in {c["dashboard_uuid"] for c in used}:
                    api.delete(f"{API}/dashboards/{board}")
                api.delete(path)
            if api.status("GET", f"{API}/connections/{conn}") == 200:
                api.delete(f"{API}/connections/{conn}")

    def metric(
        self, who: str, dataset: dict[str, Any], name: str, expr: str, kind: str = "integer"
    ) -> dict[str, Any]:
        body = {"name": name, "data_type": kind, "expr": expr, "version": dataset["version"]}
        return self.api(who).post(f"{API}/datasets/{dataset['dataset_uuid']}/metrics", body)

    def chart(
        self,
        dataset: dict[str, Any],
        what: str,
        kind: str = "Table",
        dims: tuple[str, ...] = ("table_title",),
        metric: str = COUNT,
    ) -> dict[str, Any]:
        times = {f["code"] for f in dataset["fields"] if f["kind"] == "time"}
        measure = next(m["metric_uuid"] for m in dataset["metrics"] if m["name"] == metric)
        return {
            "title": what,
            "query": {
                "dataset": dataset["dataset_uuid"],
                "dims": [{"field": d, "grain": "day" if d in times else None} for d in dims],
                "metrics": [measure],
                "filters": [],
                "sort": None,
                "limit": 1000,
                "top": None,
            },
            "view": {"type": kind, "options": {}, "metric_props": {}},
            "width": 6,
            "height": 270,
            "card_style": None,
        }

    def board(
        self,
        who: str,
        what: str,
        charts: list[dict[str, Any]],
        filters: list[dict[str, Any]] | None = None,
        group: str | None = None,
        publish: bool = True,
    ) -> dict[str, Any]:
        api = self.api(who)
        made = api.post(f"{API}/dashboards", {"name": self.named(what), "group": group})
        if charts or filters:
            doc = {
                "name": made["name"],
                "group": group,
                "description": None,
                "style": {},
                "charts": charts,
                "filters": filters or [],
                "version": made["version"],
            }
            made = api.put(f"{API}/dashboards/{made['dashboard_uuid']}", doc)
        if publish:
            path = f"{API}/dashboards/{made['dashboard_uuid']}/publish"
            made = api.post(path, {"published": True, "version": made["version"]})
        return made

    def read(self, who: str, dashboard: str) -> dict[str, Any]:
        return self.api(who).get(f"{API}/dashboards/{dashboard}")

    def objects(self, dataset: str) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT id FROM uc_data_object WHERE data_id = %(id)s",
            "atlas_usercenter",
            id=dataset,
        )


@pytest.fixture
def lab(
    config: Config,
    companies: Any,
    api_as: Callable[[Company, str], Api],
    db: Database,
    case_id: str,
    tmp_path: Path,
) -> Iterator[Lab]:
    base = companies[os.environ.get("ITEST_COMPANY", "jia")]
    copy = Company(base.id, base.code, base.name, str(tmp_path / "company.json"))
    copy.people[ADMIN] = base.people[ADMIN]
    mark = f"{case_id.replace('-', '')}{time.strftime('%H%M%S')}"
    admin = api_as(base, ADMIN)
    made = Lab(config, copy, admin, ADMIN, mark, db, "atlas_report")
    made.sign_in = lambda who: api_as(made.company, who)
    yield made
    made.tidy()


@pytest.fixture(scope="session")
def warehouse(cluster: Cluster, ops: Api) -> Iterator[Warehouse]:
    made = Warehouse(cluster)
    made.load()
    with reachable(ops, made.address()):
        yield made


@pytest.fixture
def ui(lab: Lab, page_as: Callable[[Company, str, str], Page]) -> Callable[[str, str], Page]:
    return lambda who, path: page_as(lab.company, who, f"{UI}{path}")


def card(page: Page, title: str) -> Locator:
    named = page.locator(".rp-card-title").get_by_text(title, exact=True)
    return page.locator(".rp-card").filter(has=named)


def slot(page: Page, label: str) -> Any:
    head = page.locator(".rp-slot-h").filter(has_text=re.compile(f"^{label}"))
    return page.locator(".rp-slot").filter(has=head).locator(".ant-select").first


def time_filter(**props: Any) -> dict[str, Any]:
    return {
        "kind": "time",
        "title": "日期",
        "field_code": None,
        "props": {"grain": "day", "default": "all", **props},
        "links": {},
    }


HIT = """e => {
  const r = e.getBoundingClientRect()
  const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)
  return top === e || e.contains(top)
}"""


def uncover(page: Page, title: str) -> list[str]:
    one = card(page, title)
    acts = one.locator(".rp-card-acts button")
    parts = {"拖动": one.locator(".rp-drag"), "编辑图表": acts.first, "移除": acts.last}
    covered = [name for name, part in parts.items() if not part.evaluate(HIT)]
    if covered:
        page.add_style_tag(content=".rp-card-head { position: relative; z-index: 1 }")
    return covered
