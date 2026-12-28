from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest
from atlas_itest.api import Api, ApiError
from atlas_itest.cluster import Cluster
from atlas_itest.db import Database
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

UI = "/monitoring-ops-ui"
PROXY = "/opscenter/api/systems/monitoring/proxy/monitoring"
DATABASE = "atlas_monitoring"
BOTS = "/message/v1/bots"
WRONG = "https://oapi.dingtalk.com/robot/send?access_token=itest-wrong-"
TARGET = "itest-target"
SPACE = "atlas-itest"
WATCHED, WATCHING = "atlas-prometheus", "atlas-observability"
LIVE_S = 240
FIRE_S = 180
MANIFEST = f"""
apiVersion: apps/v1
kind: Deployment
metadata: {{name: {TARGET}, namespace: {SPACE}, labels: {{app: {TARGET}}}}}
spec:
  replicas: 1
  selector: {{matchLabels: {{app: {TARGET}}}}}
  template:
    metadata: {{labels: {{app: {TARGET}}}}}
    spec:
      terminationGracePeriodSeconds: 0
      containers:
        - name: idle
          image: registry.k8s.io/pause:3.10.2
          imagePullPolicy: IfNotPresent
          resources: {{requests: {{cpu: 1m, memory: 4Mi}}, limits: {{memory: 16Mi}}}}
"""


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


@dataclass
class Alarm:
    api: Api
    db: Database
    cluster: Cluster
    mark: str
    began: datetime
    bot: str
    channel: str
    channel_name: str
    rule: str = ""
    name: str = ""

    def rows(self, query: str, **params: Any) -> list[dict[str, Any]]:
        return self.db.rows(DATABASE, query, r=self.rule, t=self.began, **params)

    def definition(self, expression: str = "value > 2") -> dict[str, Any]:
        spec = f'{{namespace="{SPACE}", deployment="{TARGET}"}}'
        return {
            "name": self.name,
            "source": "promql",
            "query": f"max by (deployment) (kube_deployment_spec_replicas{spec})",
            "dimensions": [{"column": "deployment", "name": "程序"}],
            "values": [{"column": "value", "name": "副本数"}],
            "rules": [{"id": "r1", "name": "副本太多", "expression": expression}],
            "routes": [
                {
                    "channel_uuid": self.channel,
                    "level": "critical",
                    "repeat": "once",
                    "hours": "any",
                }
            ],
        }

    def watch(self, what: str) -> None:
        self.name = f"集成测试{what}{self.mark}"
        made = self.api.post(f"{PROXY}/configs", self.definition())
        self.rule = made["config_uuid"]
        self.publish()

    def publish(self) -> None:
        self.api.post(f"{PROXY}/configs/{self.rule}/publish")
        self.settled()

    def settled(self) -> float:
        return until(lambda: self.release()["status"] == "live", LIVE_S, 3)

    def config(self) -> dict[str, Any]:
        return self.api.get(f"{PROXY}/configs/{self.rule}")

    def release(self) -> dict[str, Any]:
        return self.config()["release"]

    def replicas(self, count: int) -> None:
        self.cluster.scale(TARGET, count, SPACE)

    def alerts(self) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT alert_uuid::text AS id, ended_at, resolved_at FROM mon_alert"
            " WHERE config_uuid = %(r)s ORDER BY id"
        )

    def open_ones(self) -> list[str]:
        return [a["id"] for a in self.alerts() if a["ended_at"] is None]

    def system_ones(self) -> list[tuple[str, str]]:
        found = self.rows(
            "SELECT alert_uuid::text AS id, name FROM mon_alert"
            " WHERE kind = 'base' AND ended_at IS NULL ORDER BY id"
        )
        return [(a["name"], a["id"]) for a in found]

    def told(self, recovery: bool = False) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT status, attempts, error FROM mon_message"
            " WHERE config_uuid = %(r)s AND recovery = %(b)s ORDER BY id",
            b=recovery,
        )

    def fire(self) -> float:
        self.replicas(3)
        return until(lambda: bool(self.alerts()), FIRE_S, 3)

    def answers(self) -> bool:
        try:
            return bool(self.api.get(f"{PROXY}/base-rules")["data"])
        except ApiError:
            return False

    def blind(self) -> Any:
        return self.cluster.stopped(WATCHED, WATCHING)

    def clean(self) -> None:
        if self.rule:
            until(lambda: (self.release() or {}).get("status") != "applying", LIVE_S, 3)
            if self.config()["state"] == "on":
                self.api.post(f"{PROXY}/configs/{self.rule}/disable")
                self.settled()
            self.api.delete(f"{PROXY}/configs/{self.rule}")
        self.api.delete(f"{PROXY}/channels/{self.channel}")
        self.api.delete(f"{BOTS}/{self.bot}")


@pytest.fixture
def alarm(ops: Api, db: Database, cluster: Cluster, case_id: str) -> Iterator[Alarm]:
    (now,) = db.rows(DATABASE, "SELECT now() AS at")
    mark = f"{case_id.replace('-', '')}{now['at']:%H%M%S}"
    cluster.kubectl("apply -f -", MANIFEST)
    body = {
        "system": "monitoring",
        "channel": "dingtalk_group",
        "name": f"集成测试坏地址{mark}",
        "credential": {"url": f"{WRONG}{mark}"},
    }
    bot = ops.post(BOTS, body)["id"]
    name = f"集成测试群{mark}"
    channel = ops.post(f"{PROXY}/channels", {"name": name, "kind": "bot", "bot_uuid": bot})
    made = Alarm(ops, db, cluster, mark, now["at"], bot, channel["channel_uuid"], name)
    try:
        yield made
    finally:
        try:
            made.clean()
        finally:
            cluster.kubectl(f"-n {SPACE} delete deployment {TARGET} --ignore-not-found")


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
