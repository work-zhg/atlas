from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from uuid import UUID

from atlas_ucclient import DigitalGrants
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import AuditLog
from ..catalog.repository import ServiceRepository
from ..db.models import ALL_TOOLS, AnyService, ApiKey
from ..errors import Conflict
from ..i18n import t
from ..settings import get_settings
from .key_access import AccessCache, KeyAccess
from .objects import DataObjectRegistry
from .scopes import GrantScope, KeyScope, KeyScopes, ScopeChange
from .usercenter import DATA_SERVER, DATA_TOOL, AclEntry, UserCenter, tools_by_service

__all__ = ["Moved", "UnmovedKeys", "held_by"]


def held_by(grants: DigitalGrants) -> dict[str, set[str]]:
    app = get_settings().uc_app_code
    mine = [d for d in grants["data"] if d["app"] == app]
    return tools_by_service(
        (d["data_id"] for d in mine if d["data_code"] == DATA_SERVER),
        (d["data_id"] for d in mine if d["data_code"] == DATA_TOOL),
    )


@dataclass(frozen=True)
class Moved:
    skipped: tuple[str, ...] = ()


class UnmovedKeys:
    def __init__(
        self,
        session: AsyncSession,
        uc: UserCenter,
        cache: AccessCache,
        services: ServiceRepository,
    ) -> None:
        self._s = session
        self._uc = uc
        self._cache = cache
        self._services = services
        self._scopes = KeyScopes(session)
        self._objects = DataObjectRegistry(session)

    async def accesses(self, keys: Collection[ApiKey]) -> dict[UUID, KeyAccess]:
        subjects = {k.uuid: str(k.subject_uid) for k in keys}
        if not subjects:
            return {}
        found = await self._cache.get(list(subjects.values()))
        return {key: found[subject] for key, subject in subjects.items()}

    async def on_service(self, svc: AnyService, on_server: Collection[AclEntry]) -> list[KeyScope]:
        some = await self._s.scalar(select(ApiKey.uuid).where(ApiKey.moved.is_(False)).limit(1))
        if some is None:
            return []
        held: dict[UUID, set[str]] = defaultdict(set)
        for entry in on_server:
            if entry.level == "READ":
                held[UUID(entry.subject_id)].add(ALL_TOOLS)
        tools = [o.data_id for o in await self._objects.tools_of([svc.uuid])]
        for data_id, rows in (await self._uc.acl(DATA_TOOL, tools)).items():
            for entry in rows:
                if entry.level == "READ":
                    held[UUID(entry.subject_id)].add(data_id.partition("/")[2])
        keys = await self._s.scalars(
            select(ApiKey).where(ApiKey.moved.is_(False), ApiKey.subject_uid.in_(list(held)))
        )
        return [KeyScope.of(k.uuid, held[k.subject_uid]) for k in keys if k.subject_uid]

    async def move(
        self, key: ApiKey, *, actor: str, touching: Collection[AnyService] = ()
    ) -> Moved:
        key = await self._scopes.lock(key)
        if key.moved:
            return Moved()
        if key.holder is None:
            raise Conflict(t("key.notBound", name=key.name))
        held = await self._held(key)
        found = await self._services.named(held)
        mine = {name: svc for name, svc in found.items() if not svc.platform}
        await self._services.lock_many([*mine.values(), *touching])
        changes, skipped = await self._still_there(held, mine)
        await self._scopes.put(key.uuid, changes)
        written = (await self._scopes.of([key.uuid]))[key.uuid]
        meant = KeyAccess.of({c.service.name: c.names for c in changes})
        if written != meant or await self._held(key) != held:
            raise Conflict(t("key.moveMismatch", name=key.name))
        key.moved = True
        AuditLog.record(
            self._s,
            actor=actor,
            action="key.move",
            target=key.target,
            scopes={c.service.name: list(c.names) for c in changes},
            skipped=skipped,
        )
        return Moved(tuple(skipped))

    async def _held(self, key: ApiKey) -> dict[str, set[str]]:
        subject = str(key.subject_uid)
        grants = (await self._uc.stand_in_grants([subject])).get(subject)
        if grants is None:
            raise Conflict(t("key.standInMissing", name=key.name))
        return held_by(grants)

    async def _still_there(
        self, held: Mapping[str, set[str]], services: Mapping[str, AnyService]
    ) -> tuple[list[ScopeChange], list[str]]:
        tools = await self._services.tools_of(services.values())
        changes: list[ScopeChange] = []
        skipped: list[str] = []
        for name, wanted in sorted(held.items()):
            svc = services.get(name)
            if svc is None:
                skipped.append(name)
            elif ALL_TOOLS in wanted:
                changes.append(ScopeChange(svc, GrantScope.ALL))
            else:
                there = wanted & {tool.name for tool in tools[svc.uuid]}
                skipped += [f"{name}/{tool}" for tool in sorted(wanted - there)]
                if there:
                    changes.append(ScopeChange(svc, GrantScope.TOOLS, tuple(sorted(there))))
        return changes, skipped
