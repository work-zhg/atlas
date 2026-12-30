from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from atlas_appconfig import AppConfig
from atlas_jobs import JobScheduler
from atlas_kmsclient import KmsClient
from atlas_redis import RedisClient, RedisConfig, RedisRuntime
from atlas_tenancy import TenantScope, tenant_headers
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import AccessControl, UserCenterGateway
from .connections import (
    AddressGuard,
    ConnectionService,
    ConnectionTester,
    QueryRunner,
    QuerySlots,
    default_drivers,
)
from .connections.guard import Resolver
from .dashboards import DashboardService
from .datasets import DatasetService, DatasetUsage, SchemaCheckJob
from .db.session import get_sessionmaker
from .outline.samples import Samples
from .params import CONFIG_KEYS, Params, ParamSource
from .presets import PresetInstaller
from .query import QueryService, ResultCache
from .settings import ReportSettings

__all__ = ["Report"]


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

    @classmethod
    def build(
        cls,
        settings: ReportSettings,
        *,
        uc_transport: httpx.AsyncBaseTransport | None = None,
        kms: KmsClient | None = None,
        redis: RedisClient | None = None,
        resolver: Resolver | None = None,
        params: Params | None = None,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> Report:
        sessions = sessions or get_sessionmaker()
        uc = UserCenterGateway(
            settings.uc_base_url,
            app_code=settings.uc_app_code,
            data_code=settings.uc_data_code,
            timeout=settings.uc_timeout_s,
            transport=uc_transport,
        )
        kms = kms or KmsClient.http(
            settings.kms_url, caller=settings.uc_app_code, headers=_kms_headers
        )
        redis_rt: RedisRuntime | None = None
        if redis is None and settings.redis_url:
            redis_rt = RedisRuntime(
                RedisConfig(
                    url=settings.redis_url,
                    service=settings.redis_service,
                    login=settings.redis_login,
                )
            )
            redis = redis_rt.commands
        guard = AddressGuard(resolver, platform_networks=settings.platform_networks)
        config = AppConfig(sessions, CONFIG_KEYS)
        return cls(
            settings=settings,
            sessions=sessions,
            uc=uc,
            access=AccessControl(
                uc, ttl=settings.authz_ttl_s, manage_operation=settings.manage_operation
            ),
            kms=kms,
            redis_rt=redis_rt,
            redis=redis,
            runner=QueryRunner(
                default_drivers(),
                guard,
                kms,
                QuerySlots(redis, service=settings.redis_service),
            ),
            tester=ConnectionTester(guard),
            cache=ResultCache(redis, service=settings.redis_service),
            config=config,
            params=ParamSource(config, fixed=params),
            jobs=JobScheduler(),
        )

    def __post_init__(self) -> None:
        self.samples = Samples(self.sessions, self.query)

    async def aclose(self) -> None:
        await self.samples.aclose()
        await self.jobs.stop()
        await self.runner.aclose()
        await self.uc.aclose()
        await self.kms.aclose()
        if self.redis_rt is not None:
            await self.redis_rt.aclose()

    def now(self) -> datetime:
        return datetime.now(ZoneInfo(self.settings.timezone))

    def schema_job(self) -> SchemaCheckJob:
        return SchemaCheckJob(self.sessions, self.datasets, self.params.load)

    def connections(self, session: AsyncSession) -> ConnectionService:
        return ConnectionService(
            session,
            self.runner,
            self.tester,
            self.kms,
            kms_key=self.settings.kms_key,
            params=self.params.load,
            usage=DatasetUsage(),
        )

    def datasets(self, session: AsyncSession) -> DatasetService:
        return DatasetService(session, self.connections(session), self.access)

    def dashboards(self, session: AsyncSession) -> DashboardService:
        return DashboardService(session, self.datasets(session), self.access)

    def presets(self, session: AsyncSession, tenant: UUID) -> PresetInstaller:
        return PresetInstaller(session, self.connections(session), tenant)

    def query(self, session: AsyncSession) -> QueryService:
        datasets = self.datasets(session)
        return QueryService(
            self.access,
            datasets,
            datasets.connections,
            self.cache,
            self.params.load,
            self.now,
        )
