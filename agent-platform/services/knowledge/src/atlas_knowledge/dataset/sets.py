from __future__ import annotations

import builtins
from collections import defaultdict
from collections.abc import Sequence
from typing import Any, TypedDict
from uuid import UUID, uuid4

from atlas_base import iso
from atlas_ucclient import Level
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.auth import Principal
from ..access.permission import Visibility
from ..db.models import Dataset, KnowledgeSet
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..i18n import t
from ..runtime import Runtime
from .cards import DatasetCard, dataset_cards
from .repository import DatasetRepository

__all__ = ["MAX_MAINTAINERS", "KnowledgeSetService"]

MAX_MAINTAINERS = 20
_TOP_K = (1, 20)


class Maintainer(TypedDict):
    id: str
    name: str


class KnowledgeSetOut(TypedDict):
    id: str
    name: str
    description: str
    icon: str
    top_k: int
    maintainers: list[Maintainer]
    created_by: str
    created_at: str
    updated_at: str
    dataset_count: int
    document_count: int
    can_manage: bool


class ReadableSet(TypedDict):
    """能用的一个知识集，和其中能读的库。"""

    id: str
    name: str
    description: str
    top_k: int
    datasets: builtins.list[DatasetCard]


class KnowledgeSetService:
    def __init__(self, session: AsyncSession, rt: Runtime) -> None:
        self._s = session
        self._rt = rt
        self._repo = DatasetRepository(session)

    @staticmethod
    def _manages(ks: KnowledgeSet, p: Principal, vis: Visibility) -> bool:
        return p.auth_uid in ks.maintainers or vis.type_level == Level.OWNER

    async def _load(self, set_uuid: UUID) -> KnowledgeSet:
        ks = await self._repo.set(set_uuid)
        if ks is None:
            raise NotFound(t("collection.missing"))
        return ks

    async def manageable(self, set_uuid: UUID, p: Principal) -> KnowledgeSet:
        ks = await self._load(set_uuid)
        vis = await self._rt.access.visible(p)
        if self._manages(ks, p, vis):
            return ks
        readable = await self._repo.count_in_set(set_uuid, vis.clause)
        if not readable:
            raise NotFound(t("collection.missing"))
        raise Forbidden(t("collection.maintainerOnly"))

    async def list(
        self, p: Principal, *, keyword: str | None = None
    ) -> builtins.list[KnowledgeSetOut]:
        vis = await self._rt.access.visible(p)
        datasets = await self._repo.visible(vis.clause)
        by_set: dict[UUID, list[Dataset]] = defaultdict(list)
        for d in datasets:
            by_set[d.set_uuid].append(d)
        rows = [
            ks
            for ks in await self._repo.sets(keyword=keyword)
            if ks.uuid in by_set or self._manages(ks, p, vis) or vis.type_level != Level.NONE
        ]
        return await self._out(rows, by_set, p, vis)

    async def get(self, set_uuid: UUID, p: Principal) -> KnowledgeSetOut:
        ks = await self._load(set_uuid)
        vis = await self._rt.access.visible(p)
        datasets = await self._repo.visible(vis.clause, set_uuids=[set_uuid])
        if not datasets and not self._manages(ks, p, vis) and vis.type_level == Level.NONE:
            raise NotFound(t("collection.missing"))
        return (await self._out([ks], {ks.uuid: datasets}, p, vis))[0]

    async def _out(
        self,
        rows: Sequence[KnowledgeSet],
        by_set: dict[UUID, builtins.list[Dataset]],
        p: Principal,
        vis: Visibility,
    ) -> builtins.list[KnowledgeSetOut]:
        names = await self._rt.user_center.user_names(
            list(dict.fromkeys(u for ks in rows for u in ks.maintainers))
        )
        docs = await self._repo.current_documents(
            [d.uuid for ks in rows for d in by_set.get(ks.uuid, [])]
        )
        out: list[KnowledgeSetOut] = []
        for ks in rows:
            mine = by_set.get(ks.uuid, [])
            out.append(
                {
                    "id": str(ks.uuid),
                    "name": ks.name,
                    "description": ks.description,
                    "icon": ks.icon,
                    "top_k": ks.top_k,
                    "maintainers": [{"id": u, "name": names.get(u, u)} for u in ks.maintainers],
                    "created_by": ks.created_by,
                    "created_at": iso(ks.created_at),
                    "updated_at": iso(ks.updated_at),
                    "dataset_count": len(mine),
                    "document_count": sum(docs.get(d.uuid, 0) for d in mine),
                    "can_manage": self._manages(ks, p, vis),
                }
            )
        return out

    async def readable(
        self, p: Principal, set_ids: builtins.list[UUID] | None
    ) -> builtins.list[ReadableSet]:
        vis = await self._rt.access.visible(p)
        datasets = await self._repo.visible(vis.clause, set_uuids=set_ids)
        by_set: dict[UUID, list[Dataset]] = defaultdict(list)
        for d in datasets:
            by_set[d.set_uuid].append(d)
        if not by_set:
            return []
        sets = await self._repo.sets_by_uuid(by_set)
        cards = {c["id"]: c for c in await dataset_cards(self._s, datasets)}
        return [
            {
                "id": str(ks.uuid),
                "name": ks.name,
                "description": ks.description,
                "top_k": ks.top_k,
                "datasets": [cards[str(d.uuid)] for d in by_set[ks.uuid]],
            }
            for ks in sets
        ]

    def _fields(self, ks: KnowledgeSet, body: dict[str, Any]) -> None:
        if "name" in body:
            name = str(body["name"] or "").strip()
            if not name:
                raise Invalid(t("collection.nameRequired"))
            ks.name = name[:255]
        if "description" in body:
            ks.description = str(body["description"] or "").strip()
        if "icon" in body:
            ks.icon = str(body["icon"] or "📁")[:64]
        if "top_k" in body:
            try:
                top_k = int(body["top_k"])
            except (TypeError, ValueError) as exc:
                raise Invalid(t("collection.topKNumber")) from exc
            if not _TOP_K[0] <= top_k <= _TOP_K[1]:
                raise Invalid(t("collection.topKRange", least=_TOP_K[0], most=_TOP_K[1]))
            ks.top_k = top_k
        if "maintainers" in body:
            maintainers = list(dict.fromkeys(str(u) for u in body["maintainers"] or [] if u))
            if not maintainers:
                raise Invalid(t("collection.needMaintainer"))
            if len(maintainers) > MAX_MAINTAINERS:
                raise Invalid(t("collection.tooManyMaintainers", count=MAX_MAINTAINERS))
            ks.maintainers = maintainers

    async def create(
        self, p: Principal, body: dict[str, Any], *, set_uuid: UUID | None = None
    ) -> KnowledgeSet:
        ks = KnowledgeSet(
            uuid=set_uuid or uuid4(), maintainers=[p.auth_uid], created_by=p.uid, top_k=4
        )
        self._fields(ks, {"name": body.get("name"), **body})
        await self._repo.add_set(ks)
        return ks

    async def update(self, set_uuid: UUID, p: Principal, body: dict[str, Any]) -> KnowledgeSet:
        ks = await self.manageable(set_uuid, p)
        self._fields(ks, body)
        await self._s.flush()
        return ks

    async def delete(self, set_uuid: UUID, p: Principal) -> None:
        ks = await self.manageable(set_uuid, p)
        left = await self._repo.count_in_set(set_uuid)
        if left:
            raise Conflict(t("collection.notEmpty", count=left))
        await self._repo.delete_set(ks)
