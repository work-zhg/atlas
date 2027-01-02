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
from .scopes import KeyScope, KeyScopes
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

    async def on(
        self, services: Collection[AnyService], acl: Mapping[str, Collection[AclEntry]]
    ) -> dict[UUID, list[KeyScope]]:
        keys = list(await self._s.scalars(select(ApiKey).where(ApiKey.moved.is_(False))))
        if not keys:
            return {}
        held: dict[str, dict[UUID, set[str]]] = {s.name: defaultdict(set) for s in services}
        for name, rows in acl.items():
            for subject in _readers(rows):
                held[name][subject].add(ALL_TOOLS)
        tools = [o.data_id for o in await self._objects.tools_of([s.uuid for s in services])]
        for data_id, rows in (await self._uc.acl(DATA_TOOL, tools)).items():
            name, _, tool = data_id.partition("/")
            for subject in _readers(rows):
                held[name][subject].add(tool)
        return {
            s.uuid: [
                KeyScope.of(k.uuid, held[s.name][k.subject_uid])
                for k in keys
                if k.subject_uid in held[s.name]
            ]
            for s in services
        }

    async def move(
        self, key: ApiKey, *, actor: str, touching: Collection[AnyService] = ()
    ) -> Moved:
        [key] = await self._scopes.lock([key.uuid])
        if key.moved:
            return Moved()
        if key.holder is None:
            raise Conflict(t("key.notBound", name=key.name))
        held = await self._held(key)
        found = await self._services.named(held)
        mine = {name: svc for name, svc in found.items() if not svc.platform}
        await self._services.lock_many([*mine.values(), *touching])
        kept, skipped = await self._still_there(held, mine)
        await self._scopes.put(key.uuid, {mine[name].uuid: tools for name, tools in kept.items()})
        written = (await self._scopes.of([key.uuid]))[key.uuid]
        meant = KeyAccess.of(kept)
        if written != meant or await self._held(key) != held:
            raise Conflict(t("key.moveMismatch", name=key.name))
        key.moved = True
        AuditLog.record(
            self._s,
            actor=actor,
            action="key.move",
            target=key.target,
            scopes={name: sorted(tools) for name, tools in kept.items()},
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
    ) -> tuple[dict[str, set[str]], list[str]]:
        tools = await self._services.tools_of(services.values(), include_removed=True)
        kept: dict[str, set[str]] = {}
        skipped: list[str] = []
        for name, wanted in sorted(held.items()):
            svc = services.get(name)
            if svc is None:
                skipped.append(name)
            elif ALL_TOOLS in wanted:
                kept[name] = {ALL_TOOLS}
            else:
                there = wanted & {tool.name for tool in tools[svc.uuid]}
                skipped += [f"{name}/{tool}" for tool in sorted(wanted - there)]
                if there:
                    kept[name] = there
        return kept, skipped


def _readers(rows: Collection[AclEntry]) -> list[UUID]:
    return [UUID(row.subject_id) for row in rows if row.level == "READ"]
