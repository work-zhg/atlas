from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

import httpx
from atlas_appconfig import AppConfig
from atlas_jobs import JobScheduler
from atlas_kmsclient import KmsClient
from atlas_notices import Notices
from atlas_redis import RedisConfig, RedisRuntime
from atlas_servicekit import Sessions, transaction
from atlas_tenancy import TenantScope, tenant_headers
from sqlalchemy.ext.asyncio import AsyncSession

from .access import AccessControl, SystemRegistry
from .accounts import AccountService, VerifyCodes
from .bots import BotService, CredentialVault
from .channels import (
    DINGTALK_GROUP,
    FEISHU_GROUP,
    WECOM_GROUP,
    ChannelAdapter,
    ChannelRegistry,
    DingTalkAdapter,
    GroupWebhookAdapter,
    RawMessage,
)
from .cleanup import CleanupJob
from .console import MatchBoard, RecordService
from .db.session import get_sessionmaker
from .delivery import BotStateSink, Delivery, DeliveryService, DeliveryStatus, SystemClient
from .inbound import Inbound, InboundService, InboundStatus
from .links import LinkKeeper, LinkPresence
from .outbound import (
    SYSTEM_BUSY_TEXT,
    LiveMessages,
    OutboundService,
    PeopleFinder,
    Send,
    SendStatus,
)
from .params import CONFIG_KEYS
from .pump import Pump
from .settings import MessageSettings

__all__ = ["Message"]


def _kms_headers() -> dict[str, str]:
    return tenant_headers() if TenantScope.current() is not None else {}


class Message:
    def __init__(
        self,
        settings: MessageSettings,
        *,
        uc_transport: httpx.AsyncBaseTransport | None = None,
        system_transport: httpx.AsyncBaseTransport | None = None,
        kms: KmsClient | None = None,
        adapters: Sequence[ChannelAdapter] | None = None,
    ) -> None:
        self.settings = settings
        self.sessions: Sessions = get_sessionmaker()
        self.redis = RedisRuntime(
            RedisConfig(
                url=settings.redis_url, service=settings.redis_service, login=settings.redis_login
            )
        )
        self.notices = Notices(self.redis.notices)
        self.systems = SystemRegistry(settings.systems)
        self.access = AccessControl(settings, self.systems, transport=uc_transport)
        self.kms = kms or KmsClient.http(
            settings.kms_url, caller=settings.uc_app_code, headers=_kms_headers
        )
        self.vault = CredentialVault(self.kms, settings.kms_key)
        self.channels = ChannelRegistry(
            adapters
            if adapters is not None
            else [
                DingTalkAdapter(
                    text_limit=lambda: settings.dingtalk_text_limit,
                    live_interval_s=lambda: settings.dingtalk_stream_interval_s,
                    timeout_s=settings.channel_timeout_s,
                ),
                *(
                    GroupWebhookAdapter(kind, timeout_s=settings.channel_timeout_s)
                    for kind in (DINGTALK_GROUP, WECOM_GROUP, FEISHU_GROUP)
                ),
            ]
        )
        self.codes = VerifyCodes(self.redis.commands, service=settings.redis_service)
        self.presence = LinkPresence(self.redis.commands, service=settings.redis_service)
        self.system_client = SystemClient(
            caller=settings.uc_app_code,
            timeout_s=lambda: settings.delivery_timeout_s,
            transport=system_transport,
        )
        self.config = AppConfig(self.sessions, CONFIG_KEYS)
        self.jobs = JobScheduler()

    async def aclose(self) -> None:
        await self.jobs.stop()
        await self.notices.stop()
        await self.channels.aclose()
        await self.system_client.aclose()
        await self.access.aclose()
        await self.kms.aclose()
        await self.redis.aclose()

    def delivery(self, session: AsyncSession) -> DeliveryService:
        return DeliveryService(
            session, self.systems, self.system_client, self.notices, self._tell_busy
        )

    async def _tell_busy(self, session: AsyncSession, chat_uuid: UUID) -> None:
        await self.outbound(session).notice(chat_uuid, SYSTEM_BUSY_TEXT)

    def bots(self, session: AsyncSession) -> BotService:
        return BotService(
            session, self.channels, self.vault, BotStateSink(self.delivery(session)), self.notices
        )

    def accounts(self, session: AsyncSession) -> AccountService:
        return AccountService(session, self.codes, self.settings)

    def _finder(self, session: AsyncSession) -> PeopleFinder:
        return PeopleFinder(
            session, self.access.phones, keep=timedelta(hours=self.settings.match_hours)
        )

    def outbound(self, session: AsyncSession) -> OutboundService:
        return OutboundService(
            session,
            self.channels,
            self.bots(session),
            self.vault,
            self.notices,
            self._finder(session),
            self.access.languages,
        )

    def live(self, session: AsyncSession) -> LiveMessages:
        return LiveMessages(session, self.channels, self.vault)

    def records(self, session: AsyncSession) -> RecordService:
        return RecordService(session, self.access, self.channels, self.systems)

    def matches(self, session: AsyncSession) -> MatchBoard:
        return MatchBoard(session, self.access, self.channels, self.vault, self._finder(session))

    def inbound(self, session: AsyncSession) -> InboundService:
        return InboundService(
            session,
            self.channels,
            self.accounts(session),
            self.delivery(session),
            self.outbound(session),
            self.notices,
            self.settings,
            self.systems,
        )

    def keeper(self) -> LinkKeeper:
        async def save(bot_uuid: UUID, raw: RawMessage) -> None:
            async with transaction(self.sessions) as session:
                await self.inbound(session).accept(bot_uuid, raw)

        async def reject(bot_uuid: UUID, sealed: str, reason: str) -> None:
            async with transaction(self.sessions) as session:
                await self.bots(session).mark_invalid(bot_uuid, sealed, reason)

        return LinkKeeper(
            self.sessions, self.channels, self.vault, self.presence, save=save, reject=reject
        )

    def pumps(self) -> list[Pump]:
        async def process(key: UUID) -> None:
            try:
                async with transaction(self.sessions) as session:
                    await self.inbound(session).process(key)
            except Exception as exc:
                async with transaction(self.sessions) as session:
                    await self.inbound(session).postpone(key, type(exc).__name__)
                raise

        async def push(key: UUID) -> None:
            async with transaction(self.sessions) as session:
                await self.delivery(session).push(key)

        async def send(key: UUID) -> None:
            async with transaction(self.sessions) as session:
                await self.outbound(session).deliver(key)

        waiting = InboundStatus.RECEIVED.value
        queued, sending = SendStatus.QUEUED.value, SendStatus.SENDING.value
        return [
            Pump(
                self.sessions,
                Inbound,
                lambda m: m.inbound_uuid,
                process,
                ready=waiting,
                unfinished=[waiting],
            ),
            Pump(
                self.sessions,
                Delivery,
                lambda d: d.delivery_uuid,
                push,
                ready=DeliveryStatus.WAITING.value,
                unfinished=[DeliveryStatus.WAITING.value],
            ),
            Pump(
                self.sessions,
                Send,
                lambda s: s.send_uuid,
                send,
                ready=queued,
                unfinished=[queued, sending],
                taken=sending,
            ),
        ]

    def cleanup(self) -> CleanupJob:
        return CleanupJob(self.sessions, self.settings)
