from __future__ import annotations

import socket
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from atlas_appconfig import AppConfig
from atlas_base import utcnow
from atlas_jobs import Job, JobContext, JobScheduler, NoParams
from atlas_kmsclient import KmsClient
from atlas_kube import KubeNamespace

from .alerts import Alerts
from .calendar import BizCalendar
from .catalog import CatalogService, SourceReader, TaskKind, load_topics
from .db.session import Sessions, get_sessionmaker
from .execution import SweepJob, SyncExecutor, SyncPods, TransformExecutor, Worker
from .execution.kube import PodTemplate
from .execution.spec import SinkAddress
from .i18n import t
from .outlet import (
    AlertRegistry,
    ClosedTenants,
    MonitoringSources,
    OutletService,
    OutletSync,
    ReaderRegistry,
    ReportConnections,
    alert_catalog,
)
from .outlet.service import ReaderAddress
from .params import CONFIG_KEYS
from .release import FreshnessBoard, ReleaseService, Retention
from .runs import RunQueue
from .schedule import DeadlineWatch, RecountJob, ScheduleService, ScheduleTick
from .settings import PlatformSettings
from .warehouse import (
    AccountStore,
    ReaderLimits,
    ReaderRole,
    StarRocksWarehouse,
    Warehouse,
    WarehouseRole,
)
from .warehouse.client import WarehouseClient
from .warehouse.roles import ResourceGroups

__all__ = ["DataPlatform"]

RECOUNT_EVERY_S = 300
OUTLETS_EVERY_S = 300
SWEEP_EVERY_S = 3600
WAREHOUSE_EVERY_S = 300


class WarehouseSettingsJob(Job):
    type = "dataplatform.warehouse-settings"
    description = t("job.warehouseSettings")

    def __init__(self, groups: ResourceGroups, settings: PlatformSettings) -> None:
        self._groups = groups
        self._settings = settings

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        s = self._settings
        await self._groups.ensure(
            report_cores=s.report_cores,
            pipeline_percent=s.pipeline_cpu_percent,
            alert_percent=s.alert_cpu_percent,
            query_mem_mb=s.report_query_mem_mb,
            query_cpu_s=s.report_query_cpu_s,
        )


@dataclass
class DataPlatform:
    settings: PlatformSettings
    sessions: Sessions
    kms: KmsClient
    accounts: AccountStore
    client: WarehouseClient | None
    warehouse: Warehouse
    registry: ReaderRegistry
    alert_registry: AlertRegistry
    calendar: BizCalendar
    clock: Callable[[], datetime]
    alerts: Alerts
    catalog: CatalogService
    queue: RunQueue
    releases: ReleaseService
    freshness: FreshnessBoard
    closed: ClosedTenants
    outlets: OutletService
    schedule: ScheduleService
    deadlines: DeadlineWatch
    config: AppConfig
    jobs: JobScheduler

    @classmethod
    def build(
        cls,
        settings: PlatformSettings,
        *,
        sessions: Sessions | None = None,
        kms: KmsClient | None = None,
        warehouse: Warehouse | None = None,
        registry: ReaderRegistry | None = None,
        alert_registry: AlertRegistry | None = None,
        reader: SourceReader | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> DataPlatform:
        sessions = sessions or get_sessionmaker()
        kms = kms or KmsClient.http(settings.kms_url, caller=settings.kms_caller)
        accounts = AccountStore(sessions, kms, kms_key=settings.kms_key)
        client: WarehouseClient | None = None
        if warehouse is None:
            client = WarehouseClient(settings.warehouse_host, settings.warehouse_port, accounts)
            warehouse = StarRocksWarehouse(client)
        registry = registry or ReportConnections(
            settings.report_url, provider=settings.provider_code, key=settings.reader_key
        )
        alert_registry = alert_registry or MonitoringSources(
            settings.monitoring_url, provider=settings.provider_code, key=settings.alert_key
        )
        topics = load_topics()
        calendar = BizCalendar(ZoneInfo(settings.timezone), time.fromisoformat(settings.open_at))
        alerts = Alerts(sessions)
        catalog = CatalogService(sessions, kms, topics, kms_key=settings.kms_key, reader=reader)
        queue = RunQueue(sessions)
        releases = ReleaseService(sessions, warehouse)
        closed = ClosedTenants(sessions)
        schedule = ScheduleService(
            sessions,
            calendar=calendar,
            catalog=catalog,
            queue=queue,
            releases=releases,
            alerts=alerts,
            closed_tenants=closed.all,
        )
        return cls(
            settings=settings,
            sessions=sessions,
            kms=kms,
            accounts=accounts,
            client=client,
            warehouse=warehouse,
            registry=registry,
            alert_registry=alert_registry,
            calendar=calendar,
            clock=clock,
            alerts=alerts,
            catalog=catalog,
            queue=queue,
            releases=releases,
            freshness=FreshnessBoard(sessions, warehouse),
            closed=closed,
            outlets=OutletService(
                sessions,
                catalog=catalog,
                warehouse=warehouse,
                registry=registry,
                alerts=alert_registry,
                alert_catalog=lambda: alert_catalog(topics, settings.timezone),
                closed=closed,
                address=lambda: ReaderAddress(
                    settings.warehouse_host,
                    settings.warehouse_port,
                    ReaderLimits(settings.reader_connections),
                    ReaderLimits(settings.alert_connections, ReaderRole.ALERT),
                ),
            ),
            schedule=schedule,
            deadlines=DeadlineWatch(sessions, catalog, schedule, releases, alerts, calendar),
            config=AppConfig(sessions, CONFIG_KEYS),
            jobs=JobScheduler(),
        )

    async def aclose(self) -> None:
        await self.jobs.stop()
        if isinstance(self.registry, ReportConnections):
            await self.registry.aclose()
        if isinstance(self.alert_registry, MonitoringSources):
            await self.alert_registry.aclose()
        await self.warehouse.aclose()
        await self.kms.aclose()

    def today(self) -> date:
        return self.calendar.biz_date(self.clock())

    async def prepare(self) -> None:
        await self.catalog.load_repo()

    def register_service_jobs(self) -> None:
        if self.client is not None:
            self.jobs.register(
                WarehouseSettingsJob(ResourceGroups(self.client), self.settings),
                scope="instance",
                every=WAREHOUSE_EVERY_S,
                jitter=30,
            )
        self.jobs.register(
            ScheduleTick(self.schedule, self.deadlines, self.freshness, self.clock),
            scope="instance",
            every=self.settings.tick_every_s,
            jitter=1,
        )
        self.jobs.register(
            RecountJob(self.schedule), scope="instance", every=RECOUNT_EVERY_S, jitter=60
        )
        self.jobs.register(
            OutletSync(self.outlets, self.clock),
            scope="instance",
            every=OUTLETS_EVERY_S,
            jitter=60,
        )

    def _pods(self, kube: KubeNamespace) -> SyncPods:
        s = self.settings
        return SyncPods(kube, lambda: PodTemplate(s.sync_image, s.sync_memory_mb))

    def register_worker_jobs(self, kube: KubeNamespace) -> None:
        self.jobs.register(
            SweepJob(
                Retention(self.sessions, self.warehouse, self.catalog, in_use=self._staging_in_use),
                self._pods(kube),
                self.queue,
                self.today,
            ),
            scope="instance",
            every=SWEEP_EVERY_S,
            jitter=300,
        )

    def worker(self, kube: KubeNamespace, *, poll_s: float = 5.0) -> Worker:
        s = self.settings
        return Worker(
            self.sessions,
            name=socket.gethostname(),
            slots=s.worker_slots,
            catalog=self.catalog,
            queue=self.queue,
            releases=self.releases,
            alerts=self.alerts,
            executors={
                TaskKind.SYNC: SyncExecutor(
                    catalog=self.catalog,
                    warehouse=self.warehouse,
                    queue=self.queue,
                    releases=self.releases,
                    pods=self._pods(kube),
                    calendar=self.calendar,
                    sink=SinkAddress(s.warehouse_host, s.warehouse_port, s.warehouse_http_port),
                    account=lambda: self.accounts.get(WarehouseRole.SYNC),
                    closed_tenants=self.closed.all,
                    clock=self.clock,
                    poll_s=poll_s,
                ),
                TaskKind.TRANSFORM: TransformExecutor(
                    self.catalog, self.warehouse, self.queue, poll_s=poll_s
                ),
            },
            stall_after_s=lambda: s.stall_after_s,
        )

    async def _staging_in_use(self) -> set[str]:
        return (await self.queue.in_use())[0]
