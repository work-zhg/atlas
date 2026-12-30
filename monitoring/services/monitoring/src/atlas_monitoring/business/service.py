from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import httpx
from atlas_base import uuid7
from atlas_jobs import Job
from atlas_kmsclient import KmsClient

from ..db.session import Sessions
from ..notify import BotSender, MessengerService
from ..settings import MonitoringSettings
from .access import AccessControl
from .alerts import AlertDesk
from .catalog import CatalogBook
from .channels import TenantChannels
from .evaluate import EvaluateJob, Evaluator
from .model import BizChannel, BizMessage
from .notify import BizNotifyJob, Planner, TenantOutbox
from .preview import Previewer
from .readings import Readings
from .rules import RuleService
from .sources import SourceService
from .usage import UsageBoard
from .warehouse import StarRocks, TenantWarehouse

__all__ = ["Business"]


@dataclass
class Business:
    settings: MonitoringSettings
    access: AccessControl
    catalogs: CatalogBook
    sources: SourceService
    readings: Readings
    evaluator: Evaluator
    rules: RuleService
    alerts: AlertDesk
    channels: TenantChannels
    previewer: Previewer
    planner: Planner
    outbox: TenantOutbox
    messengers: MessengerService
    usage: UsageBoard
    sessions: Sessions
    clock: Callable[[], datetime]

    @classmethod
    def build(
        cls,
        settings: MonitoringSettings,
        *,
        sessions: Sessions,
        kms: KmsClient,
        messengers: MessengerService,
        warehouse: TenantWarehouse | None = None,
        uc_transport: httpx.AsyncBaseTransport | None = None,
        bots: BotSender | None = None,
        clock: Callable[[], datetime],
    ) -> Business:
        warehouse = warehouse or StarRocks(
            lambda: settings.biz_query_timeout_s, parallel=settings.biz_query_parallel
        )
        access = AccessControl(settings, transport=uc_transport)
        catalogs = CatalogBook(sessions)
        sources = SourceService(sessions, kms, warehouse, kms_key=settings.kms_key)
        readings = Readings(sources, warehouse, lambda: clock().timestamp())
        evaluator = Evaluator(
            sessions,
            sources=sources,
            catalogs=catalogs,
            warehouse=warehouse,
            settings=settings,
            clock=clock,
        )
        channels = TenantChannels(
            sessions,
            messengers=messengers,
            sender=bots or BotSender(),
            settings=settings,
            key=lambda: f"test:{uuid7()}",
        )
        return cls(
            settings=settings,
            access=access,
            catalogs=catalogs,
            sources=sources,
            readings=readings,
            evaluator=evaluator,
            rules=RuleService(
                sessions,
                sources=sources,
                catalogs=catalogs,
                readings=readings,
                evaluator=evaluator,
                settings=settings,
                clock=clock,
            ),
            alerts=AlertDesk(
                sessions,
                sources=sources,
                catalogs=catalogs,
                readings=readings,
                settings=settings,
                clock=clock,
            ),
            channels=channels,
            previewer=Previewer(
                sessions,
                sources=sources,
                catalogs=catalogs,
                readings=readings,
                settings=settings,
                clock=clock,
            ),
            planner=Planner(sessions, catalogs=catalogs, settings=settings, clock=clock),
            outbox=TenantOutbox(
                sessions,
                BizMessage,
                BizChannel,
                channels.send,
                clock=clock,
                parallel=settings.biz_query_parallel,
            ),
            messengers=messengers,
            usage=UsageBoard(sessions, catalogs=catalogs, access=access, clock=clock),
            sessions=sessions,
            clock=clock,
        )

    def jobs(self) -> tuple[Job, Job]:
        return (
            EvaluateJob(self.evaluator),
            BizNotifyJob(self.planner, self.outbox, self.sessions, self.clock),
        )

    async def aclose(self) -> None:
        await self.access.aclose()
