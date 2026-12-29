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

from ...db.models import HostTrust
from ...errors import AppError, Conflict
from ...i18n import t
from .builtin import BuiltinSites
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
    async def instances(self) -> list[RepoInstance]: ...


@dataclass(frozen=True)
class HostTrustState:
    endpoint: SshEndpoint
    changed: bool
    fingerprints: tuple[str, ...]
    pending: tuple[str, ...] = ()


class HostTrustRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, endpoint: SshEndpoint, *, lock: bool = False) -> HostTrust | None:
        stmt = select(HostTrust).where(
            HostTrust.host == endpoint.host, HostTrust.port == endpoint.port
        )
        if lock:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def of(self, endpoints: Iterable[SshEndpoint]) -> dict[SshEndpoint, HostTrust]:
        wanted = set(endpoints)
        if not wanted:
            return {}
        hosts = {e.host for e in wanted}
        rows = await self._session.scalars(select(HostTrust).where(HostTrust.host.in_(hosts)))
        out = {SshEndpoint(r.host, r.port): r for r in rows}
        return {e: r for e, r in out.items() if e in wanted}

    async def all(self) -> list[HostTrust]:
        stmt = select(HostTrust).order_by(HostTrust.host)
        return list((await self._session.scalars(stmt)).all())

    async def add_absent(self, rows: Sequence[HostTrust]) -> None:
        if not rows:
            return
        tenant = TenantScope.require()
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
            insert(HostTrust)
            .values(values)
            .on_conflict_do_nothing(constraint="uk_credential_host_trust")
        )

    async def flush(self) -> None:
        await self._session.flush()


class SiteCatalog:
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
        self._instances_error: AppError | None = None

    async def instances(self) -> list[RepoInstance]:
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
        sites = list(BuiltinSites.all())
        error = None
        try:
            sites += [Site.of_instance(i) for i in await self.instances()]
        except AppError as exc:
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
        if all(ref.source is not SiteSource.CODEREPO for ref in refs):
            return {}
        return {i.instance_id: i for i in await self.instances()}

    @classmethod
    def _site(cls, ref: SiteRef, instances: Mapping[str, RepoInstance]) -> Site:
        match ref.source:
            case SiteSource.BUILTIN:
                if (site := BuiltinSites.get(ref.ref)) is None:
                    raise SiteNotFound(t("site.unknownCommon"), site=ref.ref)
                return site
            case SiteSource.CODEREPO:
                if (inst := instances.get(ref.ref)) is None:
                    raise SiteNotFound(t("repo.noInstance"), instance_id=ref.ref)
                return Site.of_instance(inst)
            case SiteSource.CUSTOM:
                return Site.custom(SshEndpoint.of_text(ref.ref))

    async def ensure_trusted(self, sites: Iterable[Site]) -> None:
        hosts: dict[SshEndpoint, bool] = {}
        for site in sites:
            if site.ssh is not None and BuiltinSites.host_keys(site.ssh) is None:
                internal = site.source is SiteSource.CODEREPO
                hosts[site.ssh] = hosts.get(site.ssh, False) or internal
        known = await self._repo.of(hosts)
        found: list[HostTrust] = []
        # 逐个：每台都是另一台主机，只能逐台连；一条凭据的网站数有上限（schemas/credential.py）
        for endpoint, allow_private in hosts.items():
            if endpoint in known:
                continue
            keys = await self._scanner.scan(endpoint, allow_private=allow_private)
            found.append(
                HostTrust(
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
        wanted = set(endpoints)
        out: dict[SshEndpoint, HostKeys] = {}
        for endpoint in wanted:
            if (keys := BuiltinSites.host_keys(endpoint)) is not None:
                out[endpoint] = keys
        for endpoint, row in (await self._repo.of(wanted - set(out))).items():
            if row.trusted:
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
        row = await self._repo.get(endpoint, lock=True)
        if row is None or row.state != CHANGED or not row.pending_keys:
            raise Conflict(t("host.unchanged", endpoint=endpoint))
        keys = HostKeys.from_text(row.pending_keys)
        row.accept(keys.text(), list(keys.fingerprints), actor, datetime.now(UTC))
        await self._repo.flush()
        return HostTrustState(endpoint, changed=False, fingerprints=keys.fingerprints)

    async def recheck(self, endpoint: SshEndpoint) -> bool | None:
        row = await self._repo.get(endpoint, lock=True)
        if row is None:
            return None
        allow_private = await self._is_instance(endpoint)
        try:
            scanned = await self._scanner.scan(endpoint, allow_private=allow_private)
        except HostUnreachable as exc:
            logger.info("复查 %s 取不到主机公钥：%s", endpoint, exc.message)
            return None
        now = datetime.now(UTC)
        if scanned.same_as(HostKeys.from_text(row.keys)):
            row.unchanged(now)
            await self._repo.flush()
            return False
        if row.state != CHANGED or row.pending_keys != scanned.text():
            logger.warning("%s 的主机公钥变了：暂停它的 SSH，等用户确认", endpoint)
        row.changed(scanned.text(), now)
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
    async def fetch() -> list[tuple[tuple[str, int], UUID]]:
        async with sessionmaker() as s:
            rows = await s.execute(
                select(
                    HostTrust.host,
                    HostTrust.port,
                    HostTrust.tenant_uuid,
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

    await TenantSweep.each(fetch, handle)
    return checked, changed
