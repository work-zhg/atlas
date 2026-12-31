from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from atlas_appconfig import AppConfig
from atlas_dataviews import (
    Address,
    DataClock,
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
from atlas_kmsclient import KmsClient
from atlas_redis import RedisClient, RedisConfig, RedisRuntime
from atlas_servicekit import internal_client
from atlas_tenancy import TenantScope, tenant_headers
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import AccessControl, UserCenterGateway
from .connections import (
    AddressGuard,
    ConnectionService,
    ConnectionTester,
    PromSession,
    QueryRunner,
    QuerySlots,
    default_drivers,
)
from .connections.guard import Resolver
from .dashboards import DashboardService
from .datasets import DatasetService, EditRule, Workbench
from .db.session import get_sessionmaker
from .outline.samples import Samples
from .params import CONFIG_KEYS, Params, ParamSource
from .presets import PresetJob
from .query import Moments, QueryService, ResultCache
from .settings import ReportSettings
from .sources import MetricStore, SourceReader, ViewGate

__all__ = ["Outside", "Report"]


@dataclass(frozen=True)
class Outside:
    """服务外面的东西。测试换成替身，不写就连真的。"""

    uc_transport: httpx.AsyncBaseTransport | None = None
    kms: KmsClient | None = None
    redis: RedisClient | None = None
    resolver: Resolver | None = None
    lake: ViewReader | None = None
    prometheus: PromSession | None = None
    now: Callable[[], datetime] | None = None
    ticking: Callable[[], float] = time.monotonic


def _kms_headers() -> dict[str, str]:
    return tenant_headers() if TenantScope.current() else {}


@dataclass
class Report:
    settings: ReportSettings
    sessions: async_sessionmaker[AsyncSession]
    uc: UserCenterGateway
    access: AccessControl
    kms: KmsClient
    redis_rt: RedisRuntime | None
    redis: RedisClient | None
    runner: QueryRunner
    tester: ConnectionTester
    cache: ResultCache
    config: AppConfig
    params: ParamSource
    jobs: JobScheduler
    view_queries: ViewQueries
    permit: PersonPermit
    rights: ViewRights
    views: ViewDesk
    prices: ModelPrices
    metrics: MetricStore
    moments: Moments

    @classmethod
    def build(
        cls,
        settings: ReportSettings,
        *,
        outside: Outside | None = None,
        params: Params | None = None,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> Report:
        out = outside or Outside()
        sessions = sessions or get_sessionmaker()
        uc = UserCenterGateway(
            settings.uc_base_url,
            app_code=settings.uc_app_code,
            data_code=settings.uc_data_code,
            timeout=settings.uc_timeout_s,
            transport=out.uc_transport,
        )
        kms = out.kms or KmsClient.http(
            settings.kms_url, caller=settings.uc_app_code, headers=_kms_headers
        )
        redis, redis_rt = out.redis, None
        if redis is None and settings.redis_url:
            redis_rt = RedisRuntime(
                RedisConfig(
                    url=settings.redis_url,
                    service=settings.redis_service,
                    login=settings.redis_login,
                )
            )
            redis = redis_rt.commands
        guard = AddressGuard(out.resolver, platform_networks=settings.platform_networks)
        config = AppConfig(sessions, CONFIG_KEYS)
        source = ParamSource(config, fixed=params)
        slots = QuerySlots(redis, service=settings.redis_service)
        now = out.now or (lambda: datetime.now(ZoneInfo(settings.timezone)))

        lake = out.lake or StarRocksReader(lambda: _address(settings))
        catalog = ViewCatalog(lake, clock=out.ticking)
        view_queries = ViewQueries(lake, catalog, ViewGate(slots, source.load))
        grants = ViewGrants(
            uc.client, app=settings.uc_app_code, keep_s=lambda: settings.authz_ttl_s
        )
        permit, rights = PersonPermit(grants), ViewRights(catalog, grants)
        data = DataClock(catalog, timezone=lambda: settings.timezone, now=now)
        return cls(
            settings=settings,
            sessions=sessions,
            uc=uc,
            access=AccessControl(uc, ttl=settings.authz_ttl_s),
            kms=kms,
            redis_rt=redis_rt,
            redis=redis,
            runner=QueryRunner(default_drivers(), guard, kms, slots),
            tester=ConnectionTester(guard),
            cache=ResultCache(redis, service=settings.redis_service),
            config=config,
            params=source,
            jobs=JobScheduler(),
            view_queries=view_queries,
            permit=permit,
            rights=rights,
            views=ViewDesk(
                queries=view_queries,
                rights=rights,
                permit=permit,
                clock=data,
                connected=lambda: bool(settings.views_host),
                seconds=lambda: source.latest.default_timeout_s,
            ),
            prices=ModelPrices(view_queries),
            metrics=MetricStore(out.prometheus or _prometheus(settings), slots),
            moments=Moments(catalog, data, now=now, timezone=lambda: settings.timezone),
        )

    def __post_init__(self) -> None:
        self.samples = Samples(self.sessions, self.query)

    async def aclose(self) -> None:
        await self.samples.aclose()
        await self.jobs.stop()
        await self.runner.aclose()
        await self.metrics.aclose()
        await self.uc.aclose()
        await self.kms.aclose()
        if self.redis_rt is not None:
            await self.redis_rt.aclose()

    def now(self) -> datetime:
        return self.moments.real

    def preset_job(self) -> PresetJob:
        return PresetJob(self.sessions, self.uc.company)

    def connections(self, session: AsyncSession) -> ConnectionService:
        return ConnectionService(
            session,
            self.runner,
            self.tester,
            self.kms,
            kms_key=self.settings.kms_key,
            params=self.params.load,
        )

    def datasets(self, session: AsyncSession) -> DatasetService:
        reader = SourceReader(
            self.connections(session), self.view_queries, self.metrics, self.params.load
        )
        return DatasetService(
            session,
            reader,
            Workbench(reader, self.permit),
            self.access,
            EditRule(self.access, self.rights),
        )

    def dashboards(self, session: AsyncSession) -> DashboardService:
        return DashboardService(session, self.datasets(session), self.access, self.moments)

    def query(self, session: AsyncSession) -> QueryService:
        datasets = self.datasets(session)
        return QueryService(
            self.access,
            datasets,
            datasets.reader,
            self.cache,
            prices=self.prices,
            moments=self.moments,
            params=self.params.load,
        )


def _address(settings: ReportSettings) -> Address:
    password = settings.view_password or SecretStr("")
    return Address(settings.views_host, settings.views_port, settings.views_account, password)


def _prometheus(settings: ReportSettings) -> PromSession | None:
    if not settings.prometheus_url:
        return None
    return PromSession(internal_client("prometheus", settings.prometheus_url))
