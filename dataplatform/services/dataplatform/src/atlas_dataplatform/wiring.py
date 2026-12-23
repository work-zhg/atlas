"""组合根：两个进程共用的东西在这里装一遍。服务（serve）和执行器（worker）用的是同一份，各取各的。

★ 领域之间的扩展点在这里接：调度、执行要知道哪些企业已经关闭，由企业发布库提供。
"""

from __future__ import annotations

import os
import socket
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from atlas_appconfig import AppConfig
from atlas_jobs import Job, JobContext, JobScheduler, NoParams
from atlas_kmsclient import KmsClient

from .alerts import Alerts
from .calendar import BizCalendar
from .catalog import CatalogService, SourceReader, TaskKind, load_topics
from .db.session import Sessions, get_sessionmaker
from .db.types import utcnow
from .execution import KubeClient, SweepJob, SyncExecutor, SyncPods, TransformExecutor, Worker
from .execution.kube import PodTemplate
from .execution.spec import SinkAddress
from .outlet import ClosedTenants, OutletService, OutletSync, ReaderRegistry, ReportConnections
from .outlet.service import ReaderAddress
from .params import CONFIG_KEYS
from .release import FreshnessBoard, ReleaseService, Retention
from .runs import RunQueue
from .schedule import DeadlineWatch, RecountJob, ScheduleService, ScheduleTick
from .settings import PlatformSettings
from .warehouse import AccountStore, ReaderLimits, StarRocksWarehouse, Warehouse, WarehouseRole
from .warehouse.client import WarehouseClient
from .warehouse.roles import ResourceGroups

__all__ = ["DataPlatform"]

RECOUNT_EVERY_S = 300
OUTLETS_EVERY_S = 300
SWEEP_EVERY_S = 3600
WAREHOUSE_EVERY_S = 300


class WarehouseSettingsJob(Job):
    """★ 不放在服务启动里：分析库连不上时服务照样要起得来，运维页面上才看得到出了什么事。"""

    type = "dataplatform.warehouse-settings"
    description = "把资源组（报表、加工各分多少算力）和语句黑名单对一遍"

    def __init__(self, groups: ResourceGroups, settings: PlatformSettings) -> None:
        self._groups = groups
        self._settings = settings

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        s = self._settings
        await self._groups.ensure(
            report_cores=s.report_cores,
            pipeline_percent=s.pipeline_cpu_percent,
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
        reader: SourceReader | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> DataPlatform:
        """sessions 之后的都可注入（测试）。"""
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
        calendar = BizCalendar(ZoneInfo(settings.timezone), time.fromisoformat(settings.open_at))
        alerts = Alerts(sessions)
        catalog = CatalogService(
            sessions, kms, load_topics(), kms_key=settings.kms_key, reader=reader
        )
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
                closed=closed,
                address=lambda: ReaderAddress(
                    settings.warehouse_host,
                    settings.warehouse_port,
                    ReaderLimits(settings.reader_connections),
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
        await self.warehouse.aclose()
        await self.kms.aclose()

    def today(self) -> date:
        return self.calendar.biz_date(self.clock())

    # ───────────────────────────── 服务

    async def prepare(self) -> None:
        """服务启动时：装载加工定义（不合规就不启动）。"""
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

    # ───────────────────────────── 执行器

    def _pods(self, kube: KubeClient) -> SyncPods:
        s = self.settings
        return SyncPods(kube, lambda: PodTemplate(s.sync_image, s.sync_memory_mb))

    def register_worker_jobs(self, kube: KubeClient) -> None:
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

    def worker(self, kube: KubeClient, *, poll_s: float = 5.0) -> Worker:
        s = self.settings
        return Worker(
            self.sessions,
            # Pod 名：运维页面上看得出是谁在跑
            name=os.environ.get("HOSTNAME") or socket.gethostname(),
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
