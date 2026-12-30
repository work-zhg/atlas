from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from atlas_appconfig import AppConfig
from atlas_base import utcnow
from atlas_jobs import JobScheduler
from atlas_kmsclient import KmsClient
from prometheus_client import REGISTRY

from .alerts import AlertmanagerClient, AlertService, AlertSync
from .business import Business
from .configs import ConfigService
from .db.session import Sessions, get_sessionmaker
from .metrics import PrometheusClient
from .notify import (
    ChannelSender,
    ChannelService,
    MessengerService,
    NotifyJob,
    NotifyService,
    Sender,
)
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
from .settings import MonitoringSettings

__all__ = ["Monitoring"]

RELEASE_EVERY_S = 5
NOTIFY_EVERY_S = 10
EVALUATE_EVERY_S = 15
ALERTS_EVERY_S = 30
RULES_EVERY_S = 300
CLEANUP_EVERY_S = 6 * 3600


@dataclass
class Monitoring:
    settings: MonitoringSettings
    sessions: Sessions
    kms: KmsClient
    prometheus: PrometheusClient
    alertmanager: AlertmanagerClient
    store: RuleStore
    sender: Sender
    configs: ConfigService
    releases: ReleaseService
    alerts: AlertService
    channels: ChannelService
    messengers: MessengerService
    notify: NotifyService
    business: Business
    config: AppConfig
    jobs: JobScheduler
    clock: Callable[[], datetime]

    @classmethod
    def build(
        cls,
        settings: MonitoringSettings,
        *,
        sessions: Sessions | None = None,
        kms: KmsClient | None = None,
        prometheus: PrometheusClient | None = None,
        alertmanager: AlertmanagerClient | None = None,
        checker: RuleChecker | None = None,
        store: RuleStore | None = None,
        sender: Sender | None = None,
        messengers: MessengerService | None = None,
        business: Business | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> Monitoring:
        sessions = sessions or get_sessionmaker()
        kms = kms or KmsClient.http(settings.kms_url, caller=settings.kms_caller)
        prometheus = prometheus or PrometheusClient(
            settings.prometheus_url, timeout=settings.query_timeout_s
        )
        alertmanager = alertmanager or AlertmanagerClient(settings.alertmanager_url)
        store = store or ConfigMapStore(
            settings.rules_namespace, settings.rules_configmap, settings.rules_file
        )
        messengers = messengers or MessengerService(settings)
        sender = sender or ChannelSender(settings, kms, messengers)
        configs = ConfigService(sessions, prometheus)
        return cls(
            settings=settings,
            sessions=sessions,
            kms=kms,
            prometheus=prometheus,
            alertmanager=alertmanager,
            store=store,
            sender=sender,
            configs=configs,
            releases=ReleaseService(
                sessions,
                configs=configs,
                prometheus=prometheus,
                checker=checker or Promtool(settings.promtool),
                store=store,
                settings=settings,
                clock=clock,
            ),
            alerts=AlertService(
                sessions,
                configs=configs,
                alertmanager=alertmanager,
                prometheus=prometheus,
                clock=clock,
            ),
            channels=ChannelService(sessions, sender, configs, messengers),
            messengers=messengers,
            notify=NotifyService(
                sessions, configs=configs, sender=sender, settings=settings, clock=clock
            ),
            business=business
            or Business.build(
                settings, sessions=sessions, kms=kms, messengers=messengers, clock=clock
            ),
            config=AppConfig(sessions, CONFIG_KEYS),
            jobs=JobScheduler(),
            clock=clock,
        )

    async def aclose(self) -> None:
        await self.jobs.stop()
        await self.business.aclose()
        await self.sender.aclose()
        await self.messengers.aclose()
        await self.store.aclose()
        await self.alertmanager.aclose()
        await self.prometheus.aclose()
        await self.kms.aclose()

    def export(self) -> None:
        REGISTRY.register(self.notify.board)
        REGISTRY.register(self.business.evaluator.board)

    def withdraw(self) -> None:
        REGISTRY.unregister(self.notify.board)
        REGISTRY.unregister(self.business.evaluator.board)

    def register_jobs(self) -> None:
        s = self.settings
        evaluate, tell = self.business.jobs()
        each = (
            (evaluate, EVALUATE_EVERY_S, 3),
            (tell, NOTIFY_EVERY_S, 2),
            (ReleaseWatch(self.releases), RELEASE_EVERY_S, 1),
            (AlertSync(self.alerts), ALERTS_EVERY_S, 3),
            (NotifyJob(self.notify), NOTIFY_EVERY_S, 1),
            (RulesKeeper(self.releases), RULES_EVERY_S, 30),
            (
                CleanupJob(self.sessions, lambda: s.history_keep_days, self.clock),
                CLEANUP_EVERY_S,
                600,
            ),
        )
        for job, every, jitter in each:
            self.jobs.register(job, scope="instance", every=every, jitter=jitter)
