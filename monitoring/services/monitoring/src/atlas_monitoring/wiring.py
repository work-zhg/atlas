from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import httpx
from atlas_appconfig import AppConfig
from atlas_base import utcnow, uuid7
from atlas_dataviews import (
    Address,
    DataClock,
    LocalGate,
    ModelPrices,
    PersonPermit,
    StarRocksReader,
    ViewCatalog,
    ViewDesk,
    ViewGrants,
    ViewQueries,
    ViewReader,
    ViewRights,
)
from atlas_jobs import JobScheduler
from prometheus_client import REGISTRY
from pydantic import SecretStr

from .access import AccessControl
from .adoption.job import Adoption, AdoptJob
from .alerts import Alert
from .alerts.alertmanager import AlertmanagerClient
from .alerts.desk import AlertDesk
from .alerts.intake import AlertIntake, AlertSync
from .alerts.trend import TrendReader
from .authoring.builtin import BUILTIN_WORDS
from .authoring.seeding import BuiltinSeeding
from .authoring.service import RuleService
from .authoring.trial import TrialService
from .db.session import Sessions, get_sessionmaker
from .evaluate import EvaluateJob, Evaluator
from .metrics import PrometheusClient
from .notify.board import NotifyBoard
from .notify.channels import ChannelService
from .notify.messenger import MessengerService
from .notify.outbox import Outbox
from .notify.planner import NotifyJob, Planner
from .notify.senders import ASK_EVERY_S, ChannelSender, Sender
from .ops import CleanupJob
from .params import CONFIG_KEYS
from .release import (
    ConfigMapStore,
    Promtool,
    ReleaseService,
    ReleaseWatch,
    RuleChecker,
    RulesKeeper,
    RuleStore,
)
from .rules import Rule
from .rules.engines import RuleQueries
from .settings import MonitoringSettings
from .sight import SightReader

__all__ = ["Monitoring", "Outside"]

APP = "monitoring"
GATE_WAIT_S = 5.0
RELEASE_EVERY_S = 5
NOTIFY_EVERY_S = 10
EVALUATE_EVERY_S = 30
ALERTS_EVERY_S = 30
RULES_EVERY_S = 300
ADOPT_EVERY_S = 300
CLEANUP_EVERY_S = 6 * 3600


@dataclass(frozen=True)
class Outside:
    """服务外面的东西。测试换成替身，不写就连真的。"""

    lake: ViewReader | None = None
    prometheus: PrometheusClient | None = None
    alertmanager: AlertmanagerClient | None = None
    checker: RuleChecker | None = None
    store: RuleStore | None = None
    bot_transport: httpx.AsyncBaseTransport | None = None
    ask_every_s: float = ASK_EVERY_S
    uc_transport: httpx.AsyncBaseTransport | None = None
    message_transport: httpx.AsyncBaseTransport | None = None
    ticking: Callable[[], float] = time.monotonic


@dataclass
class Monitoring:
    settings: MonitoringSettings
    sessions: Sessions
    prometheus: PrometheusClient
    alertmanager: AlertmanagerClient
    store: RuleStore
    sender: Sender
    messengers: MessengerService
    access: AccessControl
    sights: SightReader
    views: ViewDesk
    data: DataClock
    rules: RuleService
    trials: TrialService
    releases: ReleaseService
    evaluator: Evaluator
    alerts: AlertDesk
    intake: AlertIntake
    trends: TrendReader
    channels: ChannelService
    planner: Planner
    outbox: Outbox
    board: NotifyBoard
    adoption: Adoption
    config: AppConfig
    jobs: JobScheduler
    clock: Callable[[], datetime]

    @classmethod
    def build(
        cls,
        settings: MonitoringSettings,
        *,
        sessions: Sessions | None = None,
        outside: Outside | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> Monitoring:
        out = outside or Outside()
        sessions = sessions or get_sessionmaker()
        prometheus = out.prometheus or PrometheusClient(
            settings.prometheus_url, timeout=settings.query_timeout_s
        )
        alertmanager = out.alertmanager or AlertmanagerClient(settings.alertmanager_url)
        checker = out.checker or Promtool(settings.promtool)
        store = out.store or ConfigMapStore(
            settings.rules_namespace, settings.rules_configmap, settings.rules_file
        )
        access = AccessControl(settings, transport=out.uc_transport)
        platform = access.platform.find

        lake = out.lake or StarRocksReader(lambda: _address(settings))
        catalog = ViewCatalog(lake, clock=out.ticking)
        gate = LocalGate(
            total=lambda: settings.biz_query_parallel,
            each=lambda: settings.biz_tenant_parallel,
            wait_s=lambda: GATE_WAIT_S,
        )
        view_queries = ViewQueries(lake, catalog, gate)
        grants = ViewGrants(access.uc, app=APP, keep_s=lambda: settings.authz_ttl_s)
        permit = PersonPermit(grants)
        rights = ViewRights(catalog, grants)
        data = DataClock(catalog, timezone=lambda: settings.timezone, now=clock)
        queries = RuleQueries(view_queries, prometheus, settings)

        messengers = MessengerService(settings, access.uc, message_transport=out.message_transport)
        sender = ChannelSender(
            settings,
            messengers,
            platform,
            transport=out.bot_transport,
            ask_every_s=out.ask_every_s,
        )
        evaluator = Evaluator(
            sessions,
            queries=queries,
            catalog=catalog,
            platform=platform,
            settings=settings,
            clock=clock,
        )
        releases = ReleaseService(
            sessions,
            prometheus=prometheus,
            checker=checker,
            store=store,
            settings=settings,
            builtin=BUILTIN_WORDS,
            clock=clock,
        )
        return cls(
            settings=settings,
            sessions=sessions,
            prometheus=prometheus,
            alertmanager=alertmanager,
            store=store,
            sender=sender,
            messengers=messengers,
            access=access,
            sights=SightReader(sessions, rights, used_by=(Rule.views, Alert.views)),
            views=ViewDesk(
                queries=view_queries,
                rights=rights,
                permit=permit,
                clock=data,
                connected=lambda: bool(settings.views_host),
                seconds=lambda: settings.biz_query_timeout_s,
            ),
            data=data,
            rules=RuleService(
                sessions,
                views=view_queries,
                permit=permit,
                queries=queries,
                releases=releases,
                evaluate=evaluator.evaluate,
                settings=settings,
                clock=clock,
            ),
            trials=TrialService(
                sessions,
                queries=queries,
                permit=permit,
                prices=ModelPrices(view_queries, keep_s=0),
                settings=settings,
                clock=clock,
            ),
            releases=releases,
            evaluator=evaluator,
            alerts=AlertDesk(sessions, alertmanager=alertmanager, settings=settings, clock=clock),
            intake=AlertIntake(
                sessions,
                alertmanager=alertmanager,
                prometheus=prometheus,
                queries=queries,
                settings=settings,
                clock=clock,
            ),
            trends=TrendReader(sessions, prometheus, clock),
            channels=ChannelService(
                sessions,
                messengers=messengers,
                sender=sender,
                settings=settings,
                key=lambda: f"test:{uuid7()}",
            ),
            planner=Planner(sessions, settings=settings, clock=clock),
            outbox=Outbox(
                sessions,
                sender.send,
                first=lambda: access.platform.known,
                clock=clock,
                parallel=settings.biz_query_parallel,
            ),
            board=NotifyBoard(sessions, platform),
            adoption=Adoption(
                sessions,
                platform=access.platform,
                seeding=BuiltinSeeding(sessions, platform=platform, clock=clock),
                queries=queries,
                checker=checker,
                clock=clock,
            ),
            config=AppConfig(sessions, CONFIG_KEYS),
            jobs=JobScheduler(),
            clock=clock,
        )

    async def aclose(self) -> None:
        await self.jobs.stop()
        await self.sender.aclose()
        await self.messengers.aclose()
        await self.store.aclose()
        await self.alertmanager.aclose()
        await self.prometheus.aclose()
        await self.access.aclose()

    def export(self) -> None:
        REGISTRY.register(self.board)
        REGISTRY.register(self.evaluator.board)

    def withdraw(self) -> None:
        REGISTRY.unregister(self.board)
        REGISTRY.unregister(self.evaluator.board)

    def register_jobs(self) -> None:
        s = self.settings
        each = (
            (EvaluateJob(self.evaluator), EVALUATE_EVERY_S, 3),
            (NotifyJob(self.planner, self.outbox, self.board), NOTIFY_EVERY_S, 2),
            (ReleaseWatch(self.releases), RELEASE_EVERY_S, 1),
            (AlertSync(self.intake), ALERTS_EVERY_S, 3),
            (RulesKeeper(self.releases), RULES_EVERY_S, 30),
            (AdoptJob(self.adoption, self.releases.keep), ADOPT_EVERY_S, 5),
            (
                CleanupJob(self.sessions, lambda: s.history_keep_days, self.clock),
                CLEANUP_EVERY_S,
                600,
            ),
        )
        for job, every, jitter in each:
            self.jobs.register(job, scope="instance", every=every, jitter=jitter)


def _address(settings: MonitoringSettings) -> Address:
    password = settings.view_password or SecretStr("")
    return Address(settings.views_host, settings.views_port, settings.views_account, password)
