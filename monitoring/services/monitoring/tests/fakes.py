from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import yaml
from atlas_jobs import NoParams
from atlas_kmsclient import KmsClient, LocalKms
from atlas_monitoring.alerts import AlertmanagerClient
from atlas_monitoring.alerts.jobs import AlertSync
from atlas_monitoring.configs import Definition, Message
from atlas_monitoring.db.session import Sessions
from atlas_monitoring.errors import Invalid, Unavailable
from atlas_monitoring.metrics import CollectJob, PrometheusClient, QueryResult
from atlas_monitoring.metrics.analytics import check_sql, to_result
from atlas_monitoring.notify import Channel, MessengerService, NotifyJob, SendFailed
from atlas_monitoring.settings import MonitoringSettings
from atlas_monitoring.wiring import Monitoring

SQL = """SELECT tenant_name, model, sum(cost) model_cost, count(*) model_calls
FROM dw.calls GROUP BY 1, 2"""
BEIJING = ZoneInfo("Asia/Shanghai")


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **delta: float) -> None:
        self.now += timedelta(**delta)

    def until(self, hour: int) -> None:
        local = self.now.astimezone(BEIJING)
        then = local.replace(hour=hour, minute=0, second=0, microsecond=0)
        self.now = then if then > local else then + timedelta(days=1)


class FakeAnalytics:
    def __init__(self) -> None:
        self.names = ["tenant_name", "model", "model_cost", "model_calls"]
        self.rows: list[tuple[Any, ...]] = [("企业甲", "模型 A", 8030, 51200)]
        self.error: Exception | None = None
        self.ran: list[str] = []

    async def run(self, sql: str) -> QueryResult:
        check_sql(sql, ["dw"])
        self.ran.append(sql)
        if self.error:
            raise self.error
        return to_result(self.names, self.rows, 12, None)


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

    def names(self) -> set[str]:
        return {g["name"].removeprefix("biz/") for g in self.groups()} - {"biz-revision"}


@dataclass
class FakePrometheus:
    files: RuleFiles
    answers: dict[str, list[tuple[dict[str, str], float]]] = field(default_factory=dict)
    past: list[int] = field(default_factory=list)
    base: list[dict[str, Any]] = field(default_factory=list)
    alerts: list[dict[str, str]] = field(default_factory=list)
    started: datetime = datetime(2026, 1, 1, tzinfo=UTC)
    down: bool = False
    asked: list[str] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        params = request.url.params
        match request.url.path.rsplit("/", 1)[-1]:
            case "rules":
                own = [
                    {
                        "name": g["name"],
                        "file": "business.yaml",
                        "rules": [
                            {
                                "name": r.get("record") or r["alert"],
                                "type": "recording" if "record" in r else "alerting",
                                "query": r["expr"],
                                "labels": r["labels"],
                            }
                            for r in g["rules"]
                        ],
                    }
                    for g in self.files.groups()
                ]
                data: Any = {
                    "groups": [{"name": "base", "file": "b.yaml", "rules": self.base}, *own]
                }
            case "runtimeinfo":
                data = {"startTime": self.started.isoformat().replace("+00:00", "Z")}
            case "alerts":
                data = {"alerts": [{"labels": a, "state": "firing"} for a in self.alerts]}
            case "query":
                self.asked.append(params["query"])
                if "(" in params["query"] and ")" not in params["query"]:
                    body = {"status": "error", "error": "parse error"}
                    return httpx.Response(400, json=body)
                found = self.answers.get(params["query"], [])
                data = {
                    "resultType": "vector",
                    "result": [{"metric": m, "value": [0, str(v)]} for m, v in found],
                }
            case _:
                self.asked.append(params["query"])
                end = float(params["end"])
                values = [[end - at, "1"] for at in sorted(self.past, reverse=True)]
                data = {"resultType": "matrix", "result": [{"metric": {}, "values": values}]}
        return httpx.Response(200, json={"status": "success", "data": data})


@dataclass
class FakeAlertmanager:
    clock: Clock
    firing: list[dict[str, str]] = field(default_factory=list)
    silences: dict[str, Any] = field(default_factory=dict)
    suppressed: list[dict[str, str]] = field(default_factory=list)
    summaries: dict[str, str] = field(default_factory=dict)
    english: dict[str, str] = field(default_factory=dict)
    down: bool = False

    def _show(self, labels: dict[str, str]) -> dict[str, Any]:
        return {
            "labels": labels,
            "annotations": {
                "summary": self.summaries.get(labels.get("service", ""), ""),
                **self.english,
            },
            "startsAt": self.clock().isoformat(),
            "status": {"state": "suppressed" if labels in self.suppressed else "active"},
        }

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


class FakeSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, Message]] = []
        self.fail: SendFailed | None = None
        self.keys: list[str] = []

    async def send(self, channel: Channel, message: Message, key: str) -> None:
        self.keys.append(key)
        if self.fail:
            raise self.fail
        self.sent.append((channel.name, message))

    async def aclose(self) -> None: ...


COMPANY = "00000000-0000-0000-0000-0000000c0001"
LI, WANG, GONE, SMITH = (f"00000000-0000-0000-0000-0000000d000{n}" for n in (1, 2, 3, 4))


class FakeMessage:
    def __init__(self) -> None:
        self.bots: dict[str, dict[str, Any]] = {}
        self.notices: dict[str, dict[str, Any]] = {}
        self.outcomes: dict[str, tuple[str, str | None]] = {}
        self.unfinished = 0
        self.down = False

    def create(self, kind: str = "app", name: str = "告警助手") -> UUID:
        bot = uuid4()
        self.bots[str(bot)] = {
            "id": str(bot),
            "name": name,
            "kind": kind,
            "channel_name": "钉钉" if kind == "app" else "钉钉群机器人",
            "status": "ready",
            "reason": None,
        }
        return bot

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        assert request.headers["x-caller-app"] == "monitoring"
        assert request.headers["x-tenant-id"] == COMPANY
        body = json.loads(request.content) if request.content else {}
        path = request.url.path.removeprefix("/v1")
        match request.method, path:
            case "GET", "/bots/selectable":
                query = request.url.params
                rows = [
                    b
                    for b in self.bots.values()
                    if b["kind"] == query["kind"] and query["q"] in b["name"]
                ]
                return httpx.Response(200, json={"items": rows, "total": len(rows)})
            case "POST", "/bots/batch":
                found = [self.bots[i] for i in body["ids"] if i in self.bots]
                return httpx.Response(200, json=found)
            case "POST", "/notices":
                for n in body["notices"]:
                    self.notices.setdefault(n["id"], n)
                return httpx.Response(202, json={"accepted": 1})
            case "POST", "/notices/batch":
                self.unfinished -= 1
                wait = self.unfinished >= 0
                out = [
                    {
                        **self._person("", wait),
                        "id": i,
                        "people": [self._person(u, wait) for u in self.notices[i]["to"]],
                    }
                    for i in body["ids"]
                ]
                return httpx.Response(200, json=out)
        raise AssertionError(f"没想到会调 {request.method} {path}")

    def _person(self, uid: str, wait: bool) -> dict[str, Any]:
        status, reason = ("queued", None) if wait else self.outcomes.get(uid, ("sent", None))
        return {"uid": uid, "status": status, "reason": reason}


def usercenter(request: httpx.Request) -> httpx.Response:
    assert request.headers["x-caller-app"] == "monitoring"
    path = request.url.path.removeprefix("/open/v1")
    if path == "/tenants":
        other = {"id": LI, "is_system": False}
        return httpx.Response(200, json=[other, {"id": COMPANY, "is_system": True}])
    assert request.headers["x-tenant-id"] == COMPANY
    people = [
        {"id": uid, "name": name, "account": account, "status": status, "locale": locale}
        for uid, name, account, status, locale in (
            (LI, "小李", "li", "active", "zh-CN"),
            (WANG, "小王", "wang", "active", "zh-CN"),
            (GONE, "小赵", "zhao", "disabled", "zh-CN"),
            (SMITH, "Smith", "smith", "active", "en-US"),
        )
    ]
    if path == "/users/batch":
        ids = json.loads(request.content)["ids"]
        return httpx.Response(200, json=[p for p in people if p["id"] in ids])
    q = request.url.params["q"]
    return httpx.Response(200, json={"items": [p for p in people if q in p["name"]], "total": 1})


@dataclass
class World:
    m: Monitoring
    clock: Clock
    analytics: FakeAnalytics
    files: RuleFiles
    prometheus: FakePrometheus
    alertmanager: FakeAlertmanager
    sender: FakeSender
    message: FakeMessage

    @classmethod
    async def build(cls, sessions: Sessions) -> World:
        clock, files, analytics, sender = Clock(), RuleFiles(), FakeAnalytics(), FakeSender()
        prometheus, alertmanager = FakePrometheus(files), FakeAlertmanager(clock)
        settings = MonitoringSettings()
        settings.analytics_host = "analytics.invalid"
        settings.message_url = "http://message.invalid"
        message = FakeMessage()
        m = Monitoring.build(
            settings,
            sessions=sessions,
            kms=KmsClient(LocalKms()),
            prometheus=PrometheusClient(
                "http://prometheus.invalid", timeout=5, transport=httpx.MockTransport(prometheus)
            ),
            alertmanager=AlertmanagerClient(
                "http://alertmanager.invalid", transport=httpx.MockTransport(alertmanager)
            ),
            analytics=analytics,
            checker=files,
            store=files,
            sender=sender,
            messengers=MessengerService(
                settings,
                message_transport=httpx.MockTransport(message),
                uc_transport=httpx.MockTransport(usercenter),
            ),
            clock=clock,
        )
        await m.channels.ensure_fixed()
        return cls(m, clock, analytics, files, prometheus, alertmanager, sender, message)

    async def channel(self, name: str = "财务群") -> UUID:
        from atlas_monitoring.notify import ChannelIn, ChannelKind

        bot = self.message.create("group", name)
        data = ChannelIn(name, ChannelKind.BOT, bot_uuid=bot)
        return (await self.m.channels.create(data)).channel_uuid

    async def publish(self, definition: Definition, *, settle: bool = True) -> UUID:
        config = await self.m.configs.create(definition, "小李")
        await self.m.releases.publish(config.config_uuid, await self.m.channels.ids(), "小李")
        if settle:
            await self.m.releases.watch()
        return config.config_uuid

    async def collect(self) -> None:
        m = self.m
        job = CollectJob(m.metrics, m.analytics, m.board, m.settings, self.clock)
        await job.execute(None, NoParams())  # type: ignore[arg-type]

    async def sync(self) -> None:
        job = AlertSync(self.m.alerts)
        await job.execute(None, NoParams())  # type: ignore[arg-type]

    async def notify(self) -> list[tuple[str, Message]]:
        before = len(self.sender.sent)
        job = NotifyJob(self.m.notify)
        await job.execute(None, NoParams())  # type: ignore[arg-type]
        return self.sender.sent[before:]

    def fires(self, config_uuid: UUID, rule: str = "cost", **labels: str) -> dict[str, str]:
        return {
            "alertname": "x",
            "origin": "business",
            "config": str(config_uuid),
            "rule": rule,
            **{f"d_{k}": v for k, v in labels.items()},
        }


def definition(**changes: Any) -> Definition:
    return Definition.model_validate(
        {
            "name": "企业本月模型费用偏高",
            "source": "sql",
            "query": SQL,
            "every_minutes": 5,
            "dimensions": [{"column": "tenant_name", "name": "企业"}, {"column": "model"}],
            "values": [
                {"column": "model_cost", "name": "模型费用", "unit": "元"},
                {"column": "model_calls", "name": "调用次数", "unit": "次"},
            ],
            "rules": [
                {
                    "id": "cost",
                    "name": "费用偏高",
                    "expression": "model_cost > 8000 and model_calls > 50000",
                    "hold_minutes": 0,
                }
            ],
            **changes,
        }
    )


def route(channel: UUID, **changes: Any) -> dict[str, Any]:
    return {
        "channel_uuid": str(channel),
        "level": "critical",
        "repeat": "hourly",
        "hours": "any",
        **changes,
    }
