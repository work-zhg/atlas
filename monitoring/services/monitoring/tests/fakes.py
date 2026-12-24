"""外部服务的替身，和一整套装好的平台。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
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
from atlas_monitoring.notify import Channel, NotifyJob, SendFailed
from atlas_monitoring.settings import MonitoringSettings
from atlas_monitoring.wiring import Monitoring

SQL = """SELECT tenant_name, model, sum(cost) model_cost, count(*) model_calls
FROM dw.calls GROUP BY 1, 2"""
BEIJING = ZoneInfo("Asia/Shanghai")


class Clock:
    """从现在开始（建表时的时间列用的是真的现在），要多久走多久。"""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **delta: float) -> None:
        self.now += timedelta(**delta)

    def until(self, hour: int) -> None:
        """走到下一个北京时间几点。"""
        local = self.now.astimezone(BEIJING)
        then = local.replace(hour=hour, minute=0, second=0, microsecond=0)
        self.now = then if then > local else then + timedelta(days=1)


class FakeAnalytics:
    """分析库：给什么行就查出什么行。"""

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
    """规则文件：promtool、ConfigMap、Prometheus 看到的那一份。"""

    def __init__(self) -> None:
        self.text = ""
        self.loaded = ""
        #: Prometheus 会不会换上新的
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
        """现在在算哪几条配置（组名里的编号）。"""
        return {g["name"].removeprefix("biz/") for g in self.groups()} - {"biz-revision"}


@dataclass
class FakePrometheus:
    files: RuleFiles
    #: PromQL → [(标签, 数)]
    answers: dict[str, list[tuple[dict[str, str], float]]] = field(default_factory=dict)
    #: 重算过去几天时有数的时刻，离现在几秒
    past: list[int] = field(default_factory=list)
    base: list[dict[str, Any]] = field(default_factory=list)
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
    #: 现在在响的：标签
    firing: list[dict[str, str]] = field(default_factory=list)
    silences: dict[str, Any] = field(default_factory=dict)
    down: bool = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused")
        path = request.url.path
        if path.endswith("/alerts"):
            now = self.clock().isoformat()
            return httpx.Response(200, json=[{"labels": a, "startsAt": now} for a in self.firing])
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

    async def send(self, channel: Channel, message: Message) -> None:
        if self.fail:
            raise self.fail
        self.sent.append((channel.name, message))

    async def aclose(self) -> None: ...


@dataclass
class World:
    m: Monitoring
    clock: Clock
    analytics: FakeAnalytics
    files: RuleFiles
    prometheus: FakePrometheus
    alertmanager: FakeAlertmanager
    sender: FakeSender

    @classmethod
    async def build(cls, sessions: Sessions) -> World:
        clock, files, analytics, sender = Clock(), RuleFiles(), FakeAnalytics(), FakeSender()
        prometheus, alertmanager = FakePrometheus(files), FakeAlertmanager(clock)
        settings = MonitoringSettings()
        settings.analytics_host = "analytics.invalid"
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
            clock=clock,
        )
        await m.channels.ensure_fixed()
        return cls(m, clock, analytics, files, prometheus, alertmanager, sender)

    async def channel(self, name: str = "财务群") -> UUID:
        from atlas_monitoring.notify import ChannelIn, ChannelKind

        url = f"https://open.feishu.cn/open-apis/bot/v2/hook/demo_{name}"
        return (await self.m.channels.create(ChannelIn(name, ChannelKind.BOT, url))).channel_uuid

    async def publish(self, definition: Definition, *, settle: bool = True) -> UUID:
        """建一条、发布、等它生效。"""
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
        """跑一轮通知，返回这一轮发出去的。"""
        before = len(self.sender.sent)
        job = NotifyJob(self.m.notify)
        await job.execute(None, NoParams())  # type: ignore[arg-type]
        return self.sender.sent[before:]

    def fires(self, config_uuid: UUID, rule: str = "cost", **labels: str) -> dict[str, str]:
        """Prometheus 算出来的一条业务告警带的标签。"""
        return {
            "alertname": "x",
            "origin": "business",
            "config": str(config_uuid),
            "rule": rule,
            **{f"d_{k}": v for k, v in labels.items()},
        }


def definition(**changes: Any) -> Definition:
    """企业模型费用偏高：两个维度、两个值、一条规则、没有路由。"""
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
