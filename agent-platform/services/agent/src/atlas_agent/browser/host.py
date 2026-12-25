from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol, cast
from uuid import UUID

from atlas_base import utcnow
from atlas_engine.contracts.spec import AgentSpec, spec_for_subagent
from atlas_tenancy import TenantScope
from sqlalchemy import Table, delete, func, select, update

from ..db.models import BrowserHostRow
from ..sandbox.native import WorkspaceRef
from ..sandbox.provisioning.model import BizRef, BizType, SandboxRef
from .daemon import DaemonClient, DaemonError, ViewKey
from .login import LoginVault, Site
from .plan import BrowserConfig, BrowserPlan

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..db.models import Thread
    from ..sandbox.base.lifecycle.runtime import DestroyReason
    from ..sandbox.native import NativeSandboxService
    from ..sandbox.provisioning.service import SandboxProvisioning

__all__ = [
    "SCREEN_ENV",
    "SESSION_ENV",
    "BrowserAddon",
    "BrowserHost",
    "BrowserHosts",
    "BrowserUnavailable",
    "CliBrowserHost",
    "HostRecord",
    "HostRegistry",
    "NativeBrowserHost",
    "screen_of",
    "session_env",
    "spec_of_thread",
]

logger = logging.getLogger(__name__)

SESSION_ENV = "ATLAS_BROWSER_SESSION"
SCREEN_ENV = "ATLAS_BROWSER_SCREEN"

HostKind = Literal["native", "cli"]


class BrowserUnavailable(RuntimeError):
    pass


def screen_of(thread: Thread) -> str:
    return str(thread.sandbox_thread_id)


def session_env(thread: Thread) -> dict[str, str]:
    return {SESSION_ENV: str(thread.thread_uuid), SCREEN_ENV: screen_of(thread)}


@dataclass(frozen=True)
class HostRecord:
    sandbox_uuid: UUID
    user_uuid: UUID
    kind: HostKind
    started_at: datetime
    exported_at: datetime | None

    @property
    def ref(self) -> SandboxRef:
        return SandboxRef(self.sandbox_uuid)


class HostRegistry:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def register(self, ref: SandboxRef, user: UUID, kind: HostKind) -> None:
        values = {
            "sandbox_uuid": ref.sandbox_uuid,
            "user_uuid": user,
            "kind": kind,
            "started_at": utcnow(),
            "tenant_uuid": TenantScope.require(),
        }
        table = cast(Table, BrowserHostRow.__table__)
        async with self._sessions() as session:
            dialect = session.bind.dialect.name if session.bind else "postgresql"
            if dialect in ("mysql", "mariadb"):
                from sqlalchemy.dialects.mysql import insert as mysql_insert

                stmt: Any = mysql_insert(table).values(values)
                stmt = stmt.on_duplicate_key_update(
                    started_at=stmt.inserted.started_at, updated_at=func.now()
                )
            else:
                from sqlalchemy.dialects.postgresql import insert as pg_insert

                stmt = pg_insert(table).values(values)
                stmt = stmt.on_conflict_do_update(
                    index_elements=["sandbox_uuid"],
                    set_={"started_at": stmt.excluded.started_at, "updated_at": func.now()},
                )
            await session.execute(stmt)
            await session.commit()

    async def get(self, sandbox_uuid: UUID) -> HostRecord | None:
        async with self._sessions() as session:
            row = await _row(session, sandbox_uuid)
            return None if row is None else _record(row)

    async def of_user(self, user: UUID) -> list[HostRecord]:
        async with self._sessions() as session:
            stmt = select(BrowserHostRow).where(BrowserHostRow.user_uuid == user)
            return [_record(r) for r in (await session.execute(stmt)).scalars()]

    async def exported(self, sandbox_uuid: UUID, at: datetime) -> None:
        async with self._sessions() as session:
            await session.execute(
                update(BrowserHostRow)
                .where(BrowserHostRow.sandbox_uuid == sandbox_uuid)
                .values(exported_at=at)
            )
            await session.commit()

    async def prune(self, provisioning: SandboxProvisioning) -> int:
        async with self._sessions() as session:
            rows = list((await session.execute(select(BrowserHostRow))).scalars())
        if not rows:
            return 0
        known = await provisioning.sandbox_uuids()
        gone = [r.sandbox_uuid for r in rows if r.sandbox_uuid not in known]
        await self.remove(*gone)
        return len(gone)

    async def remove(self, *sandbox_uuids: UUID) -> None:
        if not sandbox_uuids:
            return
        async with self._sessions() as session:
            await session.execute(
                delete(BrowserHostRow).where(BrowserHostRow.sandbox_uuid.in_(sandbox_uuids))
            )
            await session.commit()


async def _row(session: AsyncSession, sandbox_uuid: UUID) -> BrowserHostRow | None:
    stmt = select(BrowserHostRow).where(BrowserHostRow.sandbox_uuid == sandbox_uuid)
    return (await session.execute(stmt)).scalar_one_or_none()


def _record(row: BrowserHostRow) -> HostRecord:
    kind: HostKind = "cli" if row.kind == "cli" else "native"
    return HostRecord(row.sandbox_uuid, row.user_uuid, kind, row.started_at, row.exported_at)


class BrowserAddon:
    def __init__(
        self,
        daemon: DaemonClient,
        vault: LoginVault,
        registry: HostRegistry,
        keys: ViewKey,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._daemon = daemon
        self._vault = vault
        self._registry = registry
        self._keys = keys
        self._clock = clock

    def applies(self, req: Any) -> bool:
        return getattr(req, "browser", False) is True

    async def on_created(self, ref: SandboxRef, req: Any, *, biz_type: BizType, user: UUID) -> None:
        bundle = await self._vault.load(user)
        key = self._keys.secret_for(ref.sandbox_uuid)
        try:
            await self._daemon.start(ref, key, bundle)
        except DaemonError as exc:
            logger.warning("沙箱 %s 的浏览器守护没起来，重试一次：%s", ref.sandbox_uuid, exc)
            await self._daemon.start(ref, key, bundle)
        kind: HostKind = "cli" if biz_type is BizType.CLI_AGENT else "native"
        await self._registry.register(ref, user, kind)
        logger.info(
            "沙箱 %s 的浏览器已拉起（导入 %d 个站点）", ref.sandbox_uuid, len(bundle.sites())
        )

    async def checkpoint(self, ref: SandboxRef, *, thread: UUID | None = None) -> list[Site]:
        host = await self._registry.get(ref.sandbox_uuid)
        if host is None:
            return []
        sites = await self._vault.stored_sites(host.user_uuid)
        if not sites:
            return []
        at = self._clock()
        origins = await self._vault.stored_origins(host.user_uuid)
        bundle = await self._daemon.export(ref, sites, origins=origins)
        written = await self._vault.save(host.user_uuid, bundle, thread=thread, captured_at=at)
        await self._registry.exported(ref.sandbox_uuid, at)
        return written

    async def before_retire(self, ref: SandboxRef, reason: DestroyReason) -> None:
        if await self._registry.get(ref.sandbox_uuid) is None:
            return
        try:
            await self.checkpoint(ref)
        except Exception:
            logger.warning(
                "沙箱 %s 退役（%s）前导出登录态失败", ref.sandbox_uuid, reason, exc_info=True
            )
        finally:
            await self._registry.remove(ref.sandbox_uuid)


class BrowserHost(Protocol):
    kind: HostKind

    async def ensure(self, thread: Thread, plan: BrowserPlan, spec: AgentSpec) -> SandboxRef: ...

    async def current(self, thread: Thread) -> SandboxRef | None: ...


class NativeBrowserHost:
    kind: HostKind = "native"

    def __init__(self, native: NativeSandboxService) -> None:
        self._native = native

    async def ensure(self, thread: Thread, plan: BrowserPlan, spec: AgentSpec) -> SandboxRef:
        return await self._native.ensure(_workspace(thread), plan.sandbox(spec.sandbox))

    async def current(self, thread: Thread) -> SandboxRef | None:
        return await self._native.current(_workspace(thread))


class CliBrowserHost:
    kind: HostKind = "cli"

    def __init__(self, provisioning: SandboxProvisioning) -> None:
        self._prov = provisioning

    async def ensure(self, thread: Thread, plan: BrowserPlan, spec: AgentSpec) -> SandboxRef:
        ref = await self.current(thread)
        if ref is None:
            raise BrowserUnavailable("这个会话的会话 Pod 不在了：等智能体下一轮用到浏览器时再处理")
        return ref

    async def current(self, thread: Thread) -> SandboxRef | None:
        biz = BizRef(BizType.CLI_AGENT, thread.thread_uuid, thread.owner_uuid)
        return await self._prov.current(biz)


def _workspace(thread: Thread) -> WorkspaceRef:
    return WorkspaceRef.of_thread(thread)


class BrowserHosts:
    def __init__(
        self,
        *,
        native: BrowserHost,
        cli: BrowserHost,
        registry: HostRegistry,
        addon: BrowserAddon,
        daemon: DaemonClient,
        config: Callable[[], Awaitable[BrowserConfig]],
    ) -> None:
        self._hosts: dict[HostKind, BrowserHost] = {"native": native, "cli": cli}
        self._registry = registry
        self._addon = addon
        self._daemon = daemon
        self._config = config

    async def plan(self, spec: AgentSpec) -> BrowserPlan | None:
        return BrowserPlan.of(spec, await self._config())

    def session_env(self, thread: Thread) -> dict[str, str]:
        return session_env(thread)

    async def ensure(self, thread: Thread, spec: AgentSpec) -> SandboxRef:
        plan = await self.plan(spec)
        if plan is None:
            raise BrowserUnavailable("这个智能体没有开浏览器")
        if plan.runtime == "device":
            raise BrowserUnavailable("这个会话的浏览器在使用者自己的电脑上，不在沙箱里")
        ref = await self._hosts[plan.runtime].ensure(thread, plan, spec)
        if await self._registry.get(ref.sandbox_uuid) is None:
            raise BrowserUnavailable(
                "这个会话的沙箱是开浏览器之前建的，里面没有浏览器：等它闲置回收后再试"
            )
        return ref

    async def current(self, thread: Thread) -> SandboxRef | None:
        for kind in ("cli", "native"):
            ref = await self._hosts[kind].current(thread)
            if ref is not None and await self._registry.get(ref.sandbox_uuid) is not None:
                return ref
        return None

    async def refresh(self, thread: Thread) -> None:
        try:
            ref = await self.current(thread)
            if ref is not None:
                await self._addon.checkpoint(ref, thread=thread.thread_uuid)
        except Exception:
            logger.warning("会话 %s 段末刷新登录态失败", thread.thread_uuid, exc_info=True)

    async def forget(self, user: UUID, site: Site) -> None:
        # 逐个：每个浏览器在各自的沙箱里
        for host in await self._registry.of_user(user):
            try:
                await self._daemon.forget(host.ref, site)
            except Exception:
                logger.warning(
                    "在沙箱 %s 的浏览器里清站点 %s 失败", host.sandbox_uuid, site, exc_info=True
                )


async def spec_of_thread(session: AsyncSession, thread: Thread, version_uuid: UUID) -> AgentSpec:
    from ..repositories.agent import AgentRepository
    from ..schemas.agent import AgentSpecIn

    version = await AgentRepository(session).version(version_uuid)
    if version is None:
        raise BrowserUnavailable("智能体版本不在了")
    spec = AgentSpecIn.model_validate(version.spec).to_engine(slug="agent", name="agent")
    return spec_for_subagent(spec, thread.subagent_name) if thread.subagent_name else spec
