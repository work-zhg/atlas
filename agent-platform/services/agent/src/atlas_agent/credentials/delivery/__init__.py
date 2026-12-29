from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ...db.models import CredentialUsage
from ...errors import AppError
from ...sandbox.base.execution.values import HomeSecrets, SandboxEnv
from ...sandbox.base.network.vault import CredentialBinding
from ..effective import CredentialSubject, EffectiveCredentials, EffectiveSet
from ..kinds import CredentialKind, CredentialKinds, DeliveryRoute, Slot
from ..sites.service import SiteCatalog
from ..sites.values import GitToken, HostKeys, SshEndpoint
from ..store.service import CredentialService
from .layouts import (
    CREDENTIAL_FILES,
    PLATFORM_SSH_DIR,
    EgressBindings,
    EnvLayout,
    FileLayout,
    Opened,
    SshHomeLayout,
)
from .mask import REDACTED, SecretMask
from .notice import CredentialNotice

if TYPE_CHECKING:
    from atlas_kmsclient import KmsClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = [
    "PLATFORM_SSH_DIR",
    "REDACTED",
    "CredentialDelivery",
    "CredentialNotice",
    "GitTokenSource",
    "SecretMask",
    "TurnCredentials",
    "UsageLog",
]

logger = logging.getLogger(__name__)


def _empty_home() -> HomeSecrets:
    return HomeSecrets(PLATFORM_SSH_DIR, manifest=CREDENTIAL_FILES)


@dataclass(frozen=True)
class TurnCredentials:
    home: HomeSecrets = field(default_factory=_empty_home)
    env: SandboxEnv = field(default_factory=SandboxEnv)
    egress: tuple[CredentialBinding, ...] = ()
    mask: SecretMask = field(default_factory=SecretMask)
    notice: CredentialNotice = field(default_factory=CredentialNotice)

    def empty(self) -> bool:
        return self.home.empty() and self.env.empty() and not self.egress

    def redactor(self) -> Callable[[str], str] | None:
        return self.mask.redactor()

    def hint(self, *, egress: bool, masked: bool) -> str | None:
        return self.notice.render(egress=egress, masked=masked)


class UsageLog:
    THROTTLE = timedelta(hours=1)

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def touch(
        self, items: Sequence[Opened], root_thread_uuid: UUID, *, now: datetime | None = None
    ) -> None:
        now = now or datetime.now(UTC)
        used = {(i.credential.credential_uuid, i.credential.version) for i in items}
        if not used:
            return
        tenant = TenantScope.require()
        stmt = pg_insert(CredentialUsage).values(
            [
                {
                    "tenant_uuid": tenant,
                    "credential_uuid": credential_uuid,
                    "version": version,
                    "root_thread_uuid": root_thread_uuid,
                    "first_at": now,
                    "last_at": now,
                }
                for credential_uuid, version in sorted(used)
            ]
        )
        await self._session.execute(
            stmt.on_conflict_do_update(
                index_elements=["credential_uuid", "version", "root_thread_uuid"],
                set_={"last_at": stmt.excluded.last_at},
                where=CredentialUsage.last_at <= now - self.THROTTLE,
            )
        )

    async def last_used(self, credential_uuids: Sequence[UUID]) -> dict[UUID, datetime]:
        if not credential_uuids:
            return {}
        rows = await self._session.execute(
            select(CredentialUsage.credential_uuid, func.max(CredentialUsage.last_at))
            .where(CredentialUsage.credential_uuid.in_(list(credential_uuids)))
            .group_by(CredentialUsage.credential_uuid)
        )
        return {credential_uuid: at for credential_uuid, at in rows}

    async def of_credential(
        self, credential_uuid: UUID, *, limit: int = 50
    ) -> list[CredentialUsage]:
        stmt = (
            select(CredentialUsage)
            .where(CredentialUsage.credential_uuid == credential_uuid)
            .order_by(CredentialUsage.last_at.desc())
            .limit(limit)
        )
        return list((await self._session.scalars(stmt)).all())


class GitTokenSource(Protocol):
    async def git_tokens(self, subject: UUID) -> list[GitToken]: ...


class CredentialDelivery:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        *,
        git: GitTokenSource | None = None,
        kms: KmsClient | None = None,
    ) -> None:
        self._sessions = sessions
        self._git = git
        self._kms = kms

    async def for_turn(self, thread: Any) -> TurnCredentials:
        async with self._sessions() as session:
            effective = await EffectiveCredentials(session).for_run(thread)
            opened = await self._open(session, effective)
            ssh_items = [o for o in opened if o.credential.kind == CredentialKind.SSH]
            endpoints = {
                Slot(s).endpoint() for o in ssh_items for s in o.slots if Slot(s).kind == "ssh"
            }
            known = await SiteCatalog(session).known_hosts(endpoints)
            turn = _arrange(opened, ssh_items, known)
            if opened:
                try:
                    await UsageLog(session).touch(opened, thread.stream_thread_id)
                    await session.commit()
                except Exception:
                    logger.warning("记凭据的使用记录失败", exc_info=True)
        return await self._with_platform_git(turn, CredentialSubject.of(thread).owner.uuid)

    async def _with_platform_git(self, turn: TurnCredentials, subject: UUID) -> TurnCredentials:
        if self._git is None:
            return turn
        try:
            tokens = await self._git.git_tokens(subject)
        except AppError as exc:
            logger.warning("取 %s 的平台 Git 令牌失败，这一轮不带：%s", subject, exc.message)
            return turn
        taken = {host for binding in turn.egress for host in binding.hosts}
        added = EgressBindings.platform_git(tokens, taken)
        if not added:
            return turn
        return replace(
            turn,
            egress=(*turn.egress, *(binding for binding, _ in added)),
            notice=turn.notice.with_git([url for _, url in added]),
        )

    async def _open(self, session: AsyncSession, effective: EffectiveSet) -> list[Opened]:
        if effective.empty():
            return []
        rows = [i.row for i in effective.items]
        opened = {
            o.credential_uuid: o for o in await CredentialService(session, kms=self._kms).open(rows)
        }
        return [
            Opened(opened[i.row.credential_uuid], i.slots)
            for i in effective.items
            if i.row.credential_uuid in opened
        ]


def _arrange(
    opened: list[Opened], ssh_items: list[Opened], known: dict[SshEndpoint, HostKeys]
) -> TurnCredentials:
    def of(route: DeliveryRoute) -> list[Opened]:
        return [
            o
            for o in opened
            if CredentialKinds.delivery_of(CredentialKind(o.credential.kind)) is route
        ]

    home_items = of(DeliveryRoute.HOME_FILE)
    files = [o for o in home_items if o.credential.kind == CredentialKind.FILE]
    envs = of(DeliveryRoute.ENV)
    ssh_files, include = SshHomeLayout.build(ssh_items, known)
    home = HomeSecrets(
        PLATFORM_SSH_DIR,
        ssh_files,
        include=include,
        placed=FileLayout.build(files),
        manifest=CREDENTIAL_FILES,
    )
    mask = SecretMask.build(
        lines=[o.secret.get_secret_value() for o in home_items if o.secret is not None],
        values=[o.secret.get_secret_value() for o in envs if o.secret is not None],
    )
    return TurnCredentials(
        home=home,
        env=EnvLayout.build(envs),
        egress=tuple(EgressBindings.build(of(DeliveryRoute.EGRESS))),
        mask=mask,
        notice=CredentialNotice.build(opened, set(known)),
    )
