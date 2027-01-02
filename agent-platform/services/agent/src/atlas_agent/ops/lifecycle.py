from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_appconfig import explain
from atlas_opsapi import OPENED_BY_CENTER, Rejected, SetupItem, TenantLifecycle
from atlas_tenancy import PurgeReport
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..browser.component import BrowserComponent
from ..capacity import Quota
from ..db import models as m
from ..db.session import get_sessionmaker
from ..domain.workspace_layout import WorkspaceLayout
from ..i18n import t
from ..providers.filesystem import make_s3_client
from ..redisx import shared_redis
from ..sandbox.component import SandboxComponent

if TYPE_CHECKING:
    from ..capacity import CapacityService
    from ..settings import Settings

__all__ = ["ATLAS_PURGE_ORDER", "AtlasTenantLifecycle"]

logger = logging.getLogger(__name__)

ATLAS_PURGE_ORDER: tuple[type[Any], ...] = (
    m.DescriptionTest,
    m.DescriptionQuestion,
    m.DescriptionSubject,
    m.NotificationDelivery,
    m.Notification,
    m.ToldBefore,
    m.TaskFire,
    m.ScheduledTask,
    m.Reminder,
    m.ReminderSetting,
    m.RunEvent,
    m.RunState,
    m.Approval,
    m.MessageFeedback,
    m.PendingInput,
    m.ToolCallRow,
    m.Message,
    m.CliSession,
    m.Run,
    m.ThreadContext,
    m.ThreadMemory,
    m.MemoryBackfill,
    m.Thread,
    m.AppWorkspace,
    m.SkillUsageDaily,
    m.BotInbox,
    m.BotConversation,
    m.AgentBot,
    m.AgentVersion,
    m.Agent,
    m.SandboxBindingRow,
    m.UserSandboxRow,
    m.SandboxAccountRow,
    m.SandboxEvent,
    m.SandboxInstance,
    m.BrowserLogin,
    m.BrowserHostRow,
    m.KeyRegistration,
    m.CredentialUsage,
    m.CredentialEvent,
    m.CredentialSlot,
    m.OwnerSetting,
    m.HostTrust,
    m.Credential,
    m.Device,
    m.MemoryUserSetting,
    m.ServiceModel,
    m.Instruction,
    m.StorageUsageRow,
    m.TenantCapacityRow,
    m.AppUser,
)


_QUOTA_FIELDS = ("running_runs", "sandboxes", "storage_bytes")


class TenantPurgePlan:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], settings: Settings) -> None:
        self._sessions = sessions
        self._settings = settings

    async def next(self, budget: int) -> PurgeReport:
        report = PurgeReport()
        retired, left = await self._retire_sandboxes(budget)
        if retired:
            report.deleted["sandbox"] = retired
        if left:
            report.remaining = True
            return report
        if self._settings.workspace_configured:
            deleted, more = await self._delete_files(budget - retired)
            if deleted:
                report.deleted["object"] = deleted
            report.remaining = more
        return report

    async def _retire_sandboxes(self, limit: int | None) -> tuple[int, bool]:
        sandbox = SandboxComponent.build(self._settings, shared_redis())
        BrowserComponent.attach(self._settings, sandbox)
        return await sandbox.provisioning.retire_tenant(limit=limit)

    async def _delete_files(self, budget: int) -> tuple[int, bool]:
        async with self._sessions() as session:
            users = list(await session.scalars(select(m.AppUser.user_uuid)))
            owners = set(await session.scalars(select(m.Thread.owner_uuid).distinct()))
            spaces = list(
                await session.scalars(
                    select(m.AppWorkspace.prefix).where(m.AppWorkspace.status == "active")
                )
            )
        if budget <= 0:
            return 0, bool(users or owners or spaces)
        subjects = list(dict.fromkeys([*users, *sorted(owners - set(users))]))
        prefixes = [f"{WorkspaceLayout.of(u, u, '').user_prefix}/" for u in subjects] + spaces
        return await asyncio.to_thread(self._delete_prefixes, self._settings, prefixes, budget)

    @staticmethod
    def _delete_prefixes(settings: Settings, prefixes: list[str], budget: int) -> tuple[int, bool]:
        s3 = make_s3_client(settings)
        bucket = settings.oss_bucket
        deleted = 0
        for prefix in prefixes:
            while True:
                page = s3.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=min(budget, 1000))
                keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
                if not keys:
                    break
                s3.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
                deleted += len(keys)
                budget -= len(keys)
                if budget <= 0:
                    return deleted, True
        return deleted, False


class AtlasTenantLifecycle(TenantLifecycle):
    purge_order = ATLAS_PURGE_ORDER

    def __init__(
        self,
        capacity: CapacityService,
        settings: Settings,
        *,
        setup_items: Sequence[SetupItem] = (),
    ) -> None:
        super().__init__(get_sessionmaker(), base=m.Base)
        self._capacity = capacity
        self._settings = settings
        self.setup_items = tuple(setup_items)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        if not any(k in params for k in _QUOTA_FIELDS):
            return
        from .capacity import QuotaIn

        try:
            q = QuotaIn.model_validate({k: params.get(k) for k in _QUOTA_FIELDS})
        except ValidationError as exc:
            raise Rejected(t("ops.badQuota", exc=explain(exc))) from exc
        async with self._sessions() as session:
            await self._capacity.set_quota(
                session,
                Quota(q.running_runs, q.sandboxes, q.storage_bytes),
                by=OPENED_BY_CENTER,
            )
            await session.commit()

    async def delete_external(self, tenant_uuid: UUID, budget: int) -> PurgeReport:
        return await TenantPurgePlan(self._sessions, self._settings).next(budget)
