"""凭据 · 下发领域（c4-model/agent/credentials/code-credentials-delivery.html）。

这一轮往沙箱里放什么、让 egress 带上什么、工具输出里遮掉什么。

    CredentialDelivery.for_turn(thread)  每轮开始时调一次：向生效领域要这一轮生效的凭据、向凭据库要
                                         原文，按类型分三条路排好，连同打码规则交出，再记使用记录
    TurnCredentials                      home（SSH、文件）· env（环境变量）
                                         · egress（令牌、账号密码）· mask（打码规则）
    layouts.py                           SshHomeLayout · FileLayout · EnvLayout · EgressBindings
    mask.py                              SecretMask
    notice.py                            CredentialNotice：告诉模型有哪些凭据、怎么用（不含原文）
    UsageLog                             credential_usage：同一条凭据的同一个版本在同一个根
                                         会话里一行，一小时内不重复更新

★ 每条路都是整份覆盖：沙箱重建、停用、删除、上一轮写到一半，下一轮都自然补齐。主体没有生效的凭据
  时交出空的，沙箱照样整份覆盖（等于清掉上一轮的）。
★ 评测档沙箱、本机 CLI 不调这里：调用方知道档位和运行位置。
★ 不管怎么写进沙箱（沙箱组件按 HomeSecrets、SandboxEnv、CredentialBinding 写）。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ...db.models import CredentialUsage
from ...sandbox.base.execution.values import HomeSecrets, SandboxEnv
from ...sandbox.base.network.vault import CredentialBinding
from ..effective import EffectiveCredentials, EffectiveSet
from ..kinds import CredentialKind, CredentialKinds, DeliveryRoute, Slot
from ..sites.service import SiteCatalog
from ..sites.values import HostKeys, SshEndpoint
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
    "SecretMask",
    "TurnCredentials",
    "UsageLog",
]

logger = logging.getLogger(__name__)


def _empty_home() -> HomeSecrets:
    return HomeSecrets(PLATFORM_SSH_DIR, manifest=CREDENTIAL_FILES)


@dataclass(frozen=True)
class TurnCredentials:
    """一轮要交给沙箱和运行时的东西。只在这一轮的内存里，不落库、不进事件。"""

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
        """交给模型的说明；没有凭据时 None。参数见 CredentialNotice.render。"""
        return self.notice.render(egress=egress, masked=masked)


class UsageLog:
    """credential_usage 的读写：页面上的「最近使用」和出事后查「哪些会话拿到过」都查它。"""

    #: 同一行多久内不重复更新 last_at
    THROTTLE = timedelta(hours=1)

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def touch(
        self, items: Sequence[Opened], root_thread_uuid: UUID, *, now: datetime | None = None
    ) -> None:
        now = now or datetime.now(UTC)
        for item in items:
            c = item.credential
            row = (
                await self._session.execute(
                    select(CredentialUsage).where(
                        CredentialUsage.credential_uuid == c.credential_uuid,
                        CredentialUsage.version == c.version,
                        CredentialUsage.root_thread_uuid == root_thread_uuid,
                    )
                )
            ).scalar_one_or_none()
            if row is not None:
                if now - row.last_at >= self.THROTTLE:
                    row.last_at = now
                continue
            try:
                async with self._session.begin_nested():
                    self._session.add(
                        CredentialUsage(
                            credential_uuid=c.credential_uuid,
                            version=c.version,
                            root_thread_uuid=root_thread_uuid,
                            first_at=now,
                            last_at=now,
                        )
                    )
            except IntegrityError:
                pass  # 同一会话的另一轮刚记了这一行

    async def last_used(self, credential_uuids: Sequence[UUID]) -> dict[UUID, datetime]:
        """每条凭据最近一次被取的时间（任何版本、任何会话）。"""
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


class CredentialDelivery:
    """sessions：每轮自己开一个短事务读凭据、记使用。kms 不给就用进程里那一份。"""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], *, kms: KmsClient | None = None
    ) -> None:
        self._sessions = sessions
        self._kms = kms

    async def for_turn(self, thread: Any) -> TurnCredentials:
        """thread：这一轮所在的会话（db.models.Thread）。主体按文件主体算，子会话和根会话相同。"""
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
                    # 记在会话树的根上：用户看得到的是它
                    await UsageLog(session).touch(opened, thread.stream_thread_id)
                    await session.commit()
                except Exception:
                    logger.warning("记凭据的使用记录失败", exc_info=True)
        return turn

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
    """按类型的下发方式分三条路：HOME（SSH、文件）、命令环境（环境变量）、egress（令牌、账号密码）。"""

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
