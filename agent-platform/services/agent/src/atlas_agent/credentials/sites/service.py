"""SiteCatalog：网站领域的唯一入口；HostTrustRepository；RepoInstanceSource（扩展点）。

    pickable()                 可选网站：常见站点 + coderepo 实例（连不上的标出来）
                               + 本租户用过的其他地址
    resolve(refs)              SiteRef → Site：按来源分发（coderepo 实例整批只问一次）；
                               有一个找不到就报错（保存凭据用）
    describe(refs)             同上，找不到的只显示编号、不报错（列表用）
    ensure_trusted(sites)      SSH 网站第一次在这个租户里用到时连过去取主机公钥、记住；
                               内置站点用内置的
    known_hosts(endpoints)     下发用：每台主机认哪几行；身份变了的不给（这一轮跳过它的 SSH）
    states(endpoints)          页面用：哪几台身份变了
    accept_new(endpoint, actor)  用户点「信任新身份」：改用新取到的
    recheck(endpoint)          维护任务每天一次：再取一次，不一样就标「身份变了」，不自动换

★ 主机信任按租户记，不按凭据记：同一台 GitLab 被很多人、很多条凭据用。
★ 取主机公钥：用户填的地址只连公网；coderepo 的实例是管理员接的，可以在内网。
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from atlas_tenancy import TenantScope, TenantSweep
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ...db.models import CredentialHostTrust
from ...errors import AppError, Conflict
from .builtin import BUILTIN_SITES, builtin_host_keys
from .scanner import HostKeyScanner
from .values import (
    HostKeys,
    HostUnreachable,
    RepoInstance,
    Site,
    SiteNotFound,
    SiteRef,
    SiteSource,
    SshEndpoint,
)

__all__ = [
    "CHANGED",
    "TRUSTED",
    "HostTrustRepository",
    "HostTrustState",
    "RepoInstanceSource",
    "SiteCatalog",
    "recheck_hosts",
]

logger = logging.getLogger(__name__)

TRUSTED = "trusted"
CHANGED = "changed"


class RepoInstanceSource(Protocol):
    """coderepo 接入的实例从哪来。网站领域定义，代码仓库账号领域的 CodeRepoClient 实现。"""

    async def instances(self) -> list[RepoInstance]: ...


@dataclass(frozen=True)
class HostTrustState:
    """页面上一台主机的样子：身份变了就有 pending（新取到的指纹）。"""

    endpoint: SshEndpoint
    changed: bool
    fingerprints: tuple[str, ...]
    pending: tuple[str, ...] = ()


class HostTrustRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, endpoint: SshEndpoint, *, lock: bool = False) -> CredentialHostTrust | None:
        stmt = select(CredentialHostTrust).where(
            CredentialHostTrust.host == endpoint.host, CredentialHostTrust.port == endpoint.port
        )
        if lock:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def of(self, endpoints: Iterable[SshEndpoint]) -> dict[SshEndpoint, CredentialHostTrust]:
        wanted = set(endpoints)
        if not wanted:
            return {}
        hosts = {e.host for e in wanted}
        rows = await self._session.scalars(
            select(CredentialHostTrust).where(CredentialHostTrust.host.in_(hosts))
        )
        out = {SshEndpoint(r.host, r.port): r for r in rows}
        return {e: r for e, r in out.items() if e in wanted}

    async def all(self) -> list[CredentialHostTrust]:
        stmt = select(CredentialHostTrust).order_by(CredentialHostTrust.host)
        return list((await self._session.scalars(stmt)).all())

    async def add_absent(self, rows: Sequence[CredentialHostTrust]) -> None:
        """一条语句记下；同一租户另一个人刚记了同一台主机（撞唯一约束）就用他记的。"""
        if not rows:
            return
        tenant = TenantScope.require()  # core insert 不会自动带租户
        values = [
            {
                "tenant_uuid": tenant,
                "host": r.host,
                "port": r.port,
                "keys": r.keys,
                "fingerprints": r.fingerprints,
                "state": r.state,
                "checked_at": r.checked_at,
            }
            for r in rows
        ]
        await self._session.execute(
            insert(CredentialHostTrust)
            .values(values)
            .on_conflict_do_nothing(constraint="uk_credential_host_trust")
        )

    async def flush(self) -> None:
        await self._session.flush()


class SiteCatalog:
    """source：coderepo 的实例（没接入 coderepo 为 None）。scanner：测试里换成假的。"""

    def __init__(
        self,
        session: AsyncSession,
        source: RepoInstanceSource | None = None,
        *,
        scanner: HostKeyScanner | None = None,
    ) -> None:
        self._repo = HostTrustRepository(session)
        self._source = source
        self._scanner = scanner or HostKeyScanner()
        self._instances: list[RepoInstance] | None = None
        #: 这一次问 coderepo 出过的错：同一个 SiteCatalog 里不再问（免得每个网站都等一次超时）
        self._instances_error: AppError | None = None

    # ------------------------------------------------------------------ 网站

    async def instances(self) -> list[RepoInstance]:
        """coderepo 的实例（一个 SiteCatalog 只问一次）。没接入为空；连不上抛对方的错。"""
        if self._source is None:
            return []
        if self._instances_error is not None:
            raise self._instances_error
        if self._instances is None:
            try:
                self._instances = await self._source.instances()
            except AppError as exc:
                self._instances_error = exc
                raise
        return self._instances

    async def pickable(self) -> tuple[list[Site], str | None]:
        """→ (可选网站, 问 coderepo 时出的问题)。coderepo 连不上不报错：只少了它的实例。"""
        sites = list(BUILTIN_SITES.values())
        error = None
        try:
            sites += [Site.of_instance(i) for i in await self.instances()]
        except AppError as exc:  # coderepo 连不上、拒绝
            logger.info("列可选网站时 coderepo 不可用：%s", exc.message)
            error = exc.message
        taken = {s.ssh for s in sites if s.ssh is not None}
        for row in await self._repo.all():
            endpoint = SshEndpoint(row.host, row.port)
            if endpoint not in taken:
                sites.append(Site.custom(endpoint))
        return sites, error

    async def resolve(self, refs: Iterable[SiteRef]) -> tuple[Site, ...]:
        wanted = list(dict.fromkeys(refs))
        instances = await self._instances_for(wanted)
        return tuple(self._site(ref, instances) for ref in wanted)

    async def describe(self, refs: Iterable[SiteRef]) -> dict[SiteRef, Site]:
        """给页面看的：coderepo 连不上、实例断开了，那几个网站就只显示编号。"""
        wanted = list(dict.fromkeys(refs))
        try:
            instances = await self._instances_for(wanted)
        except AppError as exc:
            logger.info("显示凭据的网站时 coderepo 不可用：%s", exc.message)
            instances = {}
        out: dict[SiteRef, Site] = {}
        for ref in wanted:
            try:
                out[ref] = self._site(ref, instances)
            except AppError:
                out[ref] = Site.unknown(ref)
        return out

    async def _instances_for(self, refs: Iterable[SiteRef]) -> dict[str, RepoInstance]:
        """这批网站里有 coderepo 实例才问，整批只问一次。"""
        if all(ref.source is not SiteSource.CODEREPO for ref in refs):
            return {}
        return {i.instance_id: i for i in await self.instances()}

    @classmethod
    def _site(cls, ref: SiteRef, instances: Mapping[str, RepoInstance]) -> Site:
        """每种来源一个分支，只在内存里查；加一种来源 = SiteSource 加一个值 + 这里加一个分支。"""
        match ref.source:
            case SiteSource.BUILTIN:
                if (site := BUILTIN_SITES.get(ref.ref)) is None:
                    raise SiteNotFound("没有这个常见站点", site=ref.ref)
                return site
            case SiteSource.CODEREPO:
                if (inst := instances.get(ref.ref)) is None:
                    raise SiteNotFound("代码仓库里没有这个实例", instance_id=ref.ref)
                return Site.of_instance(inst)
            case SiteSource.CUSTOM:
                return Site.custom(SshEndpoint.of_text(ref.ref))

    # ------------------------------------------------------------------ 主机信任

    async def ensure_trusted(self, sites: Iterable[Site]) -> None:
        """SSH 网站第一次在这个租户里用到：连过去取一次主机公钥、记住。取不到就拒绝添加。

        内置站点（以及 coderepo 里指向 github.com 这类内置主机的）用内置的，不连。
        """
        # 同一台主机既是自定义网站又是 coderepo 实例时按实例算（可以在内网）
        hosts: dict[SshEndpoint, bool] = {}
        for site in sites:
            if site.ssh is not None and builtin_host_keys(site.ssh) is None:
                internal = site.source is SiteSource.CODEREPO
                hosts[site.ssh] = hosts.get(site.ssh, False) or internal
        known = await self._repo.of(hosts)
        found: list[CredentialHostTrust] = []
        # 逐个：每台都是另一台主机，只能逐台连；一条凭据的网站数有上限（schemas/credential.py）
        for endpoint, allow_private in hosts.items():
            if endpoint in known:
                continue
            keys = await self._scanner.scan(endpoint, allow_private=allow_private)
            found.append(
                CredentialHostTrust(
                    host=endpoint.host,
                    port=endpoint.port,
                    keys=keys.text(),
                    fingerprints=list(keys.fingerprints),
                    state=TRUSTED,
                    checked_at=datetime.now(UTC),
                )
            )
        await self._repo.add_absent(found)

    async def known_hosts(self, endpoints: Iterable[SshEndpoint]) -> dict[SshEndpoint, HostKeys]:
        """每台主机认哪几行 known_hosts。身份变了、从没记过的不在结果里：这一轮跳过它的 SSH。"""
        wanted = set(endpoints)
        out: dict[SshEndpoint, HostKeys] = {}
        for endpoint in wanted:
            if (keys := builtin_host_keys(endpoint)) is not None:
                out[endpoint] = keys
        for endpoint, row in (await self._repo.of(wanted - set(out))).items():
            if row.state == TRUSTED:
                out[endpoint] = HostKeys.from_text(row.keys)
        return out

    async def states(self, endpoints: Iterable[SshEndpoint]) -> dict[SshEndpoint, HostTrustState]:
        out: dict[SshEndpoint, HostTrustState] = {}
        for endpoint, row in (await self._repo.of(endpoints)).items():
            pending = HostKeys.from_text(row.pending_keys or "")
            out[endpoint] = HostTrustState(
                endpoint,
                changed=row.state == CHANGED,
                fingerprints=tuple(row.fingerprints or ()),
                pending=pending.fingerprints,
            )
        return out

    async def accept_new(self, endpoint: SshEndpoint, actor: UUID) -> HostTrustState:
        """用户确认是重装、迁移：改用新取到的主机公钥。"""
        row = await self._repo.get(endpoint, lock=True)
        if row is None or row.state != CHANGED or not row.pending_keys:
            raise Conflict(f"{endpoint} 的身份没有变，不用确认")
        keys = HostKeys.from_text(row.pending_keys)
        row.keys, row.fingerprints = keys.text(), list(keys.fingerprints)
        row.state, row.pending_keys, row.accepted_by_uuid = TRUSTED, None, actor
        row.checked_at = datetime.now(UTC)
        await self._repo.flush()
        return HostTrustState(endpoint, changed=False, fingerprints=keys.fingerprints)

    async def recheck(self, endpoint: SshEndpoint) -> bool | None:
        """再取一次。→ True 身份变了、False 没变、None 取不到（不改状态，明天再看）。"""
        row = await self._repo.get(endpoint, lock=True)
        if row is None:
            return None
        allow_private = await self._is_instance(endpoint)
        try:
            scanned = await self._scanner.scan(endpoint, allow_private=allow_private)
        except HostUnreachable as exc:
            logger.info("复查 %s 取不到主机公钥：%s", endpoint, exc.message)
            return None
        row.checked_at = datetime.now(UTC)
        if scanned.same_as(HostKeys.from_text(row.keys)):
            if row.state == CHANGED:  # 又变回来了（比如换回了原来的机器）
                row.state, row.pending_keys = TRUSTED, None
            await self._repo.flush()
            return False
        if row.state != CHANGED or row.pending_keys != scanned.text():
            logger.warning("%s 的主机公钥变了：暂停它的 SSH，等用户确认", endpoint)
        row.state, row.pending_keys = CHANGED, scanned.text()
        await self._repo.flush()
        return True

    async def _is_instance(self, endpoint: SshEndpoint) -> bool:
        try:
            return any(i.endpoint == endpoint for i in await self.instances())
        except AppError:
            return False


async def recheck_hosts(
    sessionmaker: async_sessionmaker[AsyncSession], source: RepoInstanceSource | None = None
) -> tuple[int, int]:
    """维护任务（每天）：各租户记住的主机逐个复查。→ (查过的, 身份变了的)。"""

    async def fetch() -> list[tuple[tuple[str, int], UUID]]:
        async with sessionmaker() as s:
            rows = await s.execute(
                select(
                    CredentialHostTrust.host,
                    CredentialHostTrust.port,
                    CredentialHostTrust.tenant_uuid,
                )
            )
            return [((h, p), t) for h, p, t in rows]

    checked = changed = 0

    async def handle(item: tuple[str, int]) -> None:
        nonlocal checked, changed
        async with sessionmaker() as s:
            result = await SiteCatalog(s, source).recheck(SshEndpoint(*item))
            await s.commit()
        if result is not None:
            checked += 1
        if result:
            changed += 1

    # 跨租户巡检的固定写法：系统范围里只取（主机, 租户），逐条进入各自的租户处理
    await TenantSweep.each(fetch, handle)
    return checked, changed
