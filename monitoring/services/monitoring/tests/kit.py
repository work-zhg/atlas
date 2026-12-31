from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import yaml
from atlas_jobs import Job, NoParams
from atlas_monitoring.adoption.job import AdoptJob
from atlas_monitoring.alerts.alertmanager import AlertmanagerClient
from atlas_monitoring.alerts.intake import AlertSync
from atlas_monitoring.api.app import create_app
from atlas_monitoring.db.session import Sessions
from atlas_monitoring.errors import Invalid, Unavailable
from atlas_monitoring.evaluate import EvaluateJob
from atlas_monitoring.metrics import PrometheusClient
from atlas_monitoring.notify.planner import NotifyJob
from atlas_monitoring.settings import MonitoringSettings
from atlas_monitoring.wiring import Monitoring, Outside
from atlas_opsapi import OperatorStamp, sign
from conftest import OPS_KEY
from view_lake import CALLS, CLOUD, NAMES, NORTH, PLATFORM, TENANT_DAY, USAGE, Lake

BEIJING = ZoneInfo("Asia/Shanghai")
PAGE = "https://atlas.example.com/monitoring-ui"
RULE, OPS = "alert:manage", "platform_alert:manage"
ALL_VIEWS = (USAGE, CALLS)

BY_DEPT = (
    f"SELECT dept_name, SUM(cost) AS cost FROM {USAGE} "
    "WHERE biz_date = CURDATE() GROUP BY dept_name"
)
MONTH = f"SELECT SUM(cost) AS cost FROM {USAGE} WHERE biz_date >= DATE_TRUNC('month', CURDATE())"
BY_TENANT = (
    f"SELECT tenant_name, SUM(cost) AS cost FROM {TENANT_DAY} "
    "WHERE biz_date = CURDATE() GROUP BY tenant_name"
)
DISK = "100 * (1 - node_filesystem_avail_bytes / node_filesystem_size_bytes)"
NODE_1, NODE_2 = {"node": "node-1", "device": "sda"}, {"node": "node-2", "device": "sda"}


def beijing(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=BEIJING)


class Clock:
    def __init__(self) -> None:
        self.now = beijing("2026-12-30T14:30").astimezone(UTC)

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **delta: float) -> None:
        self.now += timedelta(**delta)

    def at(self, text: str) -> None:
        self.now = beijing(text).astimezone(UTC)


class RuleFiles:
    def __init__(self) -> None:
        self.text = ""
        self.loaded = ""
        self.reloads = True
        self.refuse: str | None = None
        self.unwritable = False
        self.writes = 0

    async def check(self, text: str) -> None:
        if self.refuse:
            raise Invalid("RULES_REFUSED", self.refuse)

    async def write(self, text: str) -> None:
        if self.unwritable:
            raise Unavailable("RULES_UNWRITABLE", "写不进去")
        self.writes += 1
        self.text = text
        if self.reloads:
            self.loaded = text

    async def aclose(self) -> None: ...

    def groups(self) -> list[dict[str, Any]]:
        return yaml.safe_load(self.loaded)["groups"] if self.loaded else []

    def rules(self, rule_uuid: str) -> list[dict[str, Any]]:
        return next((g["rules"] for g in self.groups() if g["name"] == f"biz/{rule_uuid}"), [])


@dataclass
class FakePrometheus:
    files: RuleFiles
    answers: dict[str, list[tuple[dict[str, str], float]]] = field(default_factory=dict)
    started: datetime = datetime(2026, 1, 1, tzinfo=UTC)
    down: bool = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        params = request.url.params
        data: Any
        match request.url.path.rsplit("/", 1)[-1]:
            case "rules":
                data = {
                    "groups": [
                        {"name": g["name"], "file": "business.yaml", "rules": _loaded(g["rules"])}
                        for g in self.files.groups()
                    ]
                }
            case "runtimeinfo":
                data = {"startTime": self.started.isoformat().replace("+00:00", "Z")}
            case "metadata":
                data = {
                    "node_load1": [{"type": "gauge", "help": "1m load average", "unit": ""}],
                    "node_memory_MemTotal_bytes": [{"type": "gauge", "help": "Memory", "unit": ""}],
                }
            case "query":
                if params["query"].count("(") != params["query"].count(")"):
                    body = {"status": "error", "error": "parse error"}
                    return httpx.Response(400, json=body)
                found = self.answers.get(params["query"], [])
                data = {
                    "resultType": "vector",
                    "result": [{"metric": m, "value": [0, str(v)]} for m, v in found],
                }
            case _:
                start, end = float(params["start"]), float(params["end"])
                data = {
                    "resultType": "matrix",
                    "result": [
                        {"metric": m, "values": [[start, str(v)], [end, str(v)]]}
                        for m, v in self.answers.get(params["query"], [])
                    ],
                }
        return httpx.Response(200, json={"status": "success", "data": data})


def _loaded(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"name": r.get("record") or r["alert"], "query": r["expr"], "labels": r["labels"]}
        for r in rules
    ]


@dataclass
class FakeAlertmanager:
    clock: Clock
    firing: list[dict[str, str]] = field(default_factory=list)
    silences: dict[str, Any] = field(default_factory=dict)
    suppressed: list[dict[str, str]] = field(default_factory=list)
    down: bool = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        path = request.url.path
        if path.endswith("/alerts"):
            return httpx.Response(200, json=[self._show(a) for a in self.firing])
        if request.method == "POST":
            silence_id = f"s-{len(self.silences) + 1}"
            self.silences[silence_id] = json.loads(request.content)
            return httpx.Response(200, json={"silenceID": silence_id})
        gone = self.silences.pop(path.rsplit("/", 1)[-1], None)
        return httpx.Response(200 if gone else 404)

    def _show(self, labels: dict[str, str]) -> dict[str, Any]:
        return {
            "labels": labels,
            "annotations": {},
            "startsAt": self.clock().isoformat(),
            "status": {"state": "suppressed" if labels in self.suppressed else "active"},
        }


@dataclass
class Company:
    uuid: UUID
    name: str
    people: dict[str, dict[str, Any]] = field(default_factory=dict)
    grants: dict[str, dict[str, str]] = field(default_factory=dict)
    bots: dict[str, dict[str, Any]] = field(default_factory=dict)

    def bot(self, kind: str, name: str) -> str:
        bot = str(uuid4())
        self.bots[bot] = {
            "id": bot,
            "name": name,
            "kind": kind,
            "channel_name": "钉钉",
            "status": "ready",
            "reason": None,
        }
        return bot


class Neighbours:
    def __init__(self) -> None:
        self.companies = {str(u): Company(u, NAMES[u]) for u in (NORTH, CLOUD, PLATFORM)}
        self.notices: dict[str, tuple[Company, dict[str, Any]]] = {}
        self.failing: dict[str, str] = {}
        self.ops_group: list[str] = []
        self.ops_group_down = False

    def company(self, request: httpx.Request) -> Company:
        return self.companies[request.headers["x-tenant-id"]]

    def usercenter(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["x-caller-app"] == "monitoring"
        path = request.url.path.removeprefix("/open/v1")
        if path == "/tenants":
            rows = [
                {"id": str(c.uuid), "name": c.name, "is_system": c.uuid == PLATFORM}
                for c in self.companies.values()
            ]
            return httpx.Response(200, json=rows)
        company = self.company(request)
        body = json.loads(request.content) if request.content else {}
        if path.endswith("/authz"):
            person = company.people.get(path.split("/")[2])
            if person is None:
                return httpx.Response(404, json={"code": "USER_NOT_FOUND", "message": "没有"})
            user = {**person, "tenant_id": str(company.uuid)}
            granted = {"permissions": person["operations"], "can_access": True}
            return httpx.Response(200, json={"user": user, **granted})
        if path == "/users/batch":
            found = [company.people[i] for i in body["ids"] if i in company.people]
            return httpx.Response(200, json=found)
        if path == "/data-permissions/check/batch":
            held = company.grants.get(body["user_id"], {})
            levels = {i: held.get(i, "NONE") for i in body["data_ids"]}
            return httpx.Response(200, json={"levels": levels})
        if path == "/data-permissions/acl/batch":
            owner = {"permission": "OWNER", "subject": {"name": "企业管理员"}}
            return httpx.Response(200, json={"items": {i: [owner] for i in body["data_ids"]}})
        assert path == "/users", path
        found = [p for p in company.people.values() if request.url.params["q"] in p["name"]]
        return httpx.Response(200, json={"items": found, "total": len(found)})

    def message(self, request: httpx.Request) -> httpx.Response:
        company = self.company(request)
        body = json.loads(request.content) if request.content else {}
        match request.method, request.url.path.removeprefix("/v1"):
            case "GET", "/bots/selectable":
                query = request.url.params
                rows = [b for b in company.bots.values() if b["kind"] == query["kind"]]
                return httpx.Response(200, json={"items": rows, "total": len(rows)})
            case "POST", "/bots/batch":
                rows = [company.bots[i] for i in body["ids"] if i in company.bots]
                return httpx.Response(200, json=rows)
            case "POST", "/notices":
                for n in body["notices"]:
                    if n["bot_id"] not in company.bots:
                        return httpx.Response(404, json={"code": "X", "message": "机器人不存在"})
                    self.notices.setdefault(n["id"], (company, n))
                return httpx.Response(202, json={"accepted": 1})
            case "POST", "/notices/batch":
                return httpx.Response(200, json=[self._result(i) for i in body["ids"]])
        raise AssertionError(f"没想到会调 {request.method} {request.url.path}")

    def _result(self, notice: str) -> dict[str, Any]:
        company, sent = self.notices[notice]
        why = self.failing.get(company.bots[sent["bot_id"]]["name"])
        status = {"status": "failed" if why else "sent", "reason": why}
        people = [{"uid": uid, **status} for uid in sent["to"]]
        return {"id": notice, **status, "people": people}

    def webhook(self, request: httpx.Request) -> httpx.Response:
        if self.ops_group_down:
            return httpx.Response(200, json={"code": 19021, "msg": "sign match fail"})
        self.ops_group.append(json.loads(request.content)["content"]["text"])
        return httpx.Response(200, json={"code": 0})


class Person:
    def __init__(self, city: City, company: Company, uid: str, locale: str) -> None:
        self.city = city
        self.company = company
        self.uid = uid
        self.locale = locale
        self.extra: Mapping[str, str] = {}

    async def __call__(
        self, method: str, path: str, body: Any = None, *, status: int | None = None, **query: Any
    ) -> Any:
        r = await self.city.http.request(
            method,
            f"/v1{path}",
            json=body,
            params=query,
            headers={
                "X-Tenant-Id": str(self.company.uuid),
                "X-Uid": self.uid,
                "Accept-Language": self.locale,
                **self.extra,
            },
        )
        wanted = (status,) if status is not None else (200, 201, 204)
        assert r.status_code in wanted, (method, path, r.status_code, r.text)
        return r.json() if r.content else None

    async def channel(self, name: str = "费用群", *people: str, **more: Any) -> str:
        kind = "person" if people else "bot"
        bot = self.company.bot("app" if people else "group", name)
        body = {"name": name, "kind": kind, "bot_uuid": bot, "people": list(people), **more}
        return (await self("POST", "/channels", body))["channel_uuid"]

    async def save(self, definition: dict[str, Any], **more: Any) -> str:
        engine = more.pop("engine", "sql")
        body = {"engine": engine, "definition": definition, "publish": True, **more}
        return (await self("POST", "/rules", body))["rule_uuid"]

    async def firing(self, **query: Any) -> list[dict[str, Any]]:
        return (await self("GET", "/alerts", **query))["data"]

    async def ended(self) -> list[dict[str, Any]]:
        return (await self("GET", "/alerts", ended=True))["data"]

    async def rule(self, rule_uuid: str) -> dict[str, Any]:
        return await self("GET", f"/rules/{rule_uuid}")

    def told(self) -> list[dict[str, Any]]:
        return [n for owner, n in self.city.around.notices.values() if owner is self.company]


def when(text: str, *channels: str, level: str = "warning", hold: int = 0) -> dict[str, Any]:
    return {"when": text, "level": level, "channels": [*channels], "hold_minutes": hold}


def rule(*conditions: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {
        "name": "部门费用超限",
        "query": BY_DEPT,
        "columns": [{"name": "cost", "title": "今日费用", "unit": "元"}],
        "conditions": [*conditions],
        **changes,
    }


@dataclass
class City:
    m: Monitoring
    clock: Clock
    lake: Lake
    files: RuleFiles
    prometheus: FakePrometheus
    alertmanager: FakeAlertmanager
    around: Neighbours
    http: httpx.AsyncClient

    @classmethod
    async def build(cls, sessions: Sessions) -> City:
        clock, files, around, lake = Clock(), RuleFiles(), Neighbours(), Lake()
        prometheus, alertmanager = FakePrometheus(files), FakeAlertmanager(clock)
        settings = MonitoringSettings()
        settings.message_url = "http://message.invalid"
        settings.views_host = "starrocks.invalid"
        settings.biz_page_url, settings.authz_ttl_s = PAGE, 0
        m = Monitoring.build(
            settings,
            sessions=sessions,
            outside=Outside(
                lake=lake,
                prometheus=PrometheusClient(
                    "http://prometheus.invalid",
                    timeout=5,
                    transport=httpx.MockTransport(prometheus),
                ),
                alertmanager=AlertmanagerClient(
                    "http://alertmanager.invalid", transport=httpx.MockTransport(alertmanager)
                ),
                checker=files,
                store=files,
                bot_transport=httpx.MockTransport(around.webhook),
                ask_every_s=0,
                uc_transport=httpx.MockTransport(around.usercenter),
                message_transport=httpx.MockTransport(around.message),
                ticking=lambda: clock().timestamp(),
            ),
            clock=clock,
        )
        app = create_app(settings=settings, monitoring=m)
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        return cls(m, clock, lake, files, prometheus, alertmanager, around, http)

    async def aclose(self) -> None:
        await self.http.aclose()
        await self.m.aclose()

    def person(
        self,
        tenant: UUID,
        name: str,
        *operations: str,
        views: tuple[str, ...] = (),
        locale: str = "zh-CN",
    ) -> Person:
        company, uid = self.around.companies[str(tenant)], str(uuid4())
        company.people[uid] = {
            "id": uid,
            "name": name,
            "account": name,
            "status": "active",
            "locale": locale,
            "operations": operations,
        }
        company.grants[uid] = dict.fromkeys(views, "READ")
        return Person(self, company, uid, locale)

    def lin(self, name: str = "林溪", **more: Any) -> Person:
        return self.person(NORTH, name, RULE, **{"views": ALL_VIEWS, **more})

    def chen(self) -> Person:
        return self.person(PLATFORM, "陈默", OPS, views=(*ALL_VIEWS, TENANT_DAY))

    async def ops(self, method: str, path: str, body: Any = None, *, status: int = 200) -> Any:
        raw = json.dumps(body, default=str).encode() if body is not None else b""
        stamp = OperatorStamp(operator_name="陈默")
        headers = sign(OPS_KEY.encode(), method, path.split("?")[0], raw, stamp=stamp)
        r = await self.http.request(
            method, path, content=raw, headers={**headers, "Content-Type": "application/json"}
        )
        assert r.status_code == status, (method, path, r.status_code, r.text)
        return r.json() if r.content else None

    def spend(self, by_dept: Mapping[str, float], tenant: UUID = NORTH) -> None:
        self.lake.spend(tenant, max(self.lake.until.values()).date(), by_dept)

    def updated(self, text: str) -> None:
        at = beijing(text)
        self.lake.until = dict.fromkeys(self.lake.until, at.replace(tzinfo=None))
        self.clock.now = (at + timedelta(minutes=1)).astimezone(UTC)

    async def adopt(self) -> None:
        await self._do(AdoptJob(self.m.adoption, self.m.releases.keep))

    async def _do(self, job: Job[Any]) -> None:
        await job.execute(None, NoParams())  # type: ignore[arg-type]

    async def evaluate(self) -> None:
        await self._do(EvaluateJob(self.m.evaluator))

    async def notify(self) -> None:
        await self._do(NotifyJob(self.m.planner, self.m.outbox, self.m.board))

    async def sync(self) -> None:
        await self._do(AlertSync(self.m.intake))

    async def tick(self) -> None:
        await self.evaluate()
        await self.notify()

    def fires(self, rule_uuid: str, hit: int = 0, **labels: str) -> dict[str, str]:
        one = {
            "alertname": "x",
            "origin": "business",
            "rule": rule_uuid,
            "hit": str(hit),
            "severity": "warning",
            **labels,
        }
        self.alertmanager.firing.append(one)
        return one
