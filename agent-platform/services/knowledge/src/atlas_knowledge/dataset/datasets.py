from __future__ import annotations

import asyncio
import builtins
import logging
import re
from typing import Any, ClassVar, Literal
from uuid import UUID, uuid4

from atlas_tenancy import TenantNaming
from atlas_ucclient import GrantInfo
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.auth import Principal
from ..access.permission import DatasetAccess, Visibility
from ..access.perms import Grant
from ..db.models import Dataset, MetadataField
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..i18n import t
from ..models.embedding import DEFAULT_EMBEDDING_MODEL
from ..runtime import Runtime
from .enhancements import normalize_enhancements
from .events import DatasetCreated, DatasetDeleted, MetadataFieldDefined
from .fields import BUILTIN_FIELDS
from .metadata import field_def
from .repository import DatasetRepository
from .retrieval_config import (
    RetrievalConfig,
    suggested_thresholds,
)
from .sets import KnowledgeSetService

__all__ = ["DatasetService"]

logger = logging.getLogger(__name__)

type SharingPresetName = Literal["only_me", "all_team", "partial_members"]


_FIELD_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


class SharingPreset:
    _LEVEL: ClassVar[dict[str, str]] = {"read": "READ", "write": "WRITE"}

    @classmethod
    def grants(cls, owner: str, preset: SharingPresetName, members: Any) -> list[Grant]:
        out = [Grant("OWNER", "user", owner)]
        if preset == "partial_members":
            out += [
                Grant(cls._LEVEL[level], "user", pid)
                for pid, level in cls._members(members)
                if pid != owner
            ]
        return out

    @staticmethod
    def _members(raw: Any) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for item in raw or []:
            if isinstance(item, str):
                pid, level = item, "read"
            else:
                pid, level = str(item.get("id") or ""), str(item.get("level") or "read")
            if not pid:
                continue
            if level not in ("read", "write"):
                raise Invalid(t("grant.badLevel"))
            out.append((pid, level))
        return out


def _set_uuid(raw: Any) -> UUID:
    try:
        return UUID(str(raw))
    except ValueError as exc:
        raise Invalid(t("collection.badId")) from exc


class DatasetService:
    def __init__(self, session: AsyncSession, rt: Runtime) -> None:
        self._s = session
        self._rt = rt
        self._repo = DatasetRepository(session)
        self.last_visibility: Visibility | None = None

    async def access(self, dataset_uuid: UUID, p: Principal) -> DatasetAccess:
        return await self._rt.access.dataset(self._s, dataset_uuid, p)

    async def list(
        self,
        p: Principal,
        *,
        page: int = 1,
        limit: int = 20,
        keyword: str | None = None,
        set_uuid: UUID | None = None,
    ) -> tuple[list[Dataset], int]:
        vis = await self._rt.access.visible(p)
        self.last_visibility = vis
        return await self._repo.page(
            vis.clause, set_uuid=set_uuid, keyword=keyword, page=page, limit=limit
        )

    async def stats(self, dataset_uuids: builtins.list[UUID]) -> dict[UUID, dict[str, int]]:
        found = await self._repo.stats(dataset_uuids)
        return {u: {"document_count": c, "word_count": w} for u, (c, w) in found.items()}

    async def grants(self, access: DatasetAccess) -> builtins.list[GrantInfo]:
        return await self._rt.perms.acl(str(access.ds.uuid))

    def _operator(self, access: DatasetAccess) -> str:
        access.require_admin()
        return access.p.auth_uid

    async def add_grants(self, access: DatasetAccess, grants: builtins.list[Grant]) -> None:
        await self._rt.perms.grant(str(access.ds.uuid), self._operator(access), grants)

    async def _own_acl(self, access: DatasetAccess, acl_id: str) -> None:
        if acl_id not in {a["id"] for a in await self.grants(access)}:
            raise NotFound(t("grant.missing"))

    async def update_grant(
        self, access: DatasetAccess, acl_id: str, *, level: str | None, include_sub: bool | None
    ) -> None:
        operator = self._operator(access)
        await self._own_acl(access, acl_id)
        await self._rt.perms.update(acl_id, operator, level=level, include_sub=include_sub)

    async def revoke_grant(self, access: DatasetAccess, acl_id: str) -> None:
        operator = self._operator(access)
        await self._own_acl(access, acl_id)
        await self._rt.perms.revoke(acl_id, operator)

    async def create(self, p: Principal, body: dict[str, Any]) -> Dataset:
        if not p.has("kb:create"):
            raise Forbidden(t("access.cannotCreate"))
        name = str(body.get("name") or "").strip()
        if not name:
            raise Invalid(t("base.nameRequired"))
        permission: SharingPresetName = body.get("permission") or "only_me"
        vis = body.get("visibility") or ("public" if permission == "all_team" else "private")
        doc_form = body.get("doc_form") or "text_model"
        provider = body.get("embedding_provider") or "fastembed"
        model_name = body.get("embedding_model")
        if not model_name:
            remote = await self._rt.storage_capacity.config.get(DEFAULT_EMBEDDING_MODEL)
            if remote:
                provider, model_name = "openai_compatible", remote
            else:
                model_name = self._rt.settings.embedding_model
        model = await asyncio.to_thread(self._rt.registry.embedding, provider, model_name)
        dataset_uuid = uuid4()
        sets = KnowledgeSetService(self._s, self._rt)
        if body.get("set_id"):
            set_uuid = (await sets.manageable(_set_uuid(body["set_id"]), p)).uuid
        else:
            set_uuid = (await sets.create(p, {"name": name}, set_uuid=dataset_uuid)).uuid
        ds = Dataset(
            uuid=dataset_uuid,
            name=name[:255],
            description=str(body.get("description") or ""),
            icon=str(body.get("icon") or "📚")[:64],
            owner_id=p.auth_uid,
            set_uuid=set_uuid,
            visibility=vis,
            retrieval_config=RetrievalConfig.for_new_dataset(
                body.get("retrieval_config"),
                suggested=await suggested_thresholds(self._rt.storage_capacity.config, model_name),
            ),
            enhancements=normalize_enhancements(body.get("enhancements")),
            doc_form=doc_form,
            storage_prefix=TenantNaming.object_prefix(
                self._rt.settings.oss_prefix, str(dataset_uuid)
            ),
            created_by=p.uid,
        )
        await self._repo.add(ds)
        await self._rt.events.publish(
            self._s,
            self._rt,
            DatasetCreated(ds, provider, model_name, model.dim, actor=p.uid),
        )
        await self._rt.perms.create(
            str(ds.uuid), ds.name, SharingPreset.grants(p.auth_uid, permission, body.get("members"))
        )
        return ds

    async def update(self, access: DatasetAccess, body: dict[str, Any]) -> Dataset:
        ds = access.ds
        access.require_write()
        if "name" in body:
            name = str(body["name"] or "").strip()
            if not name:
                raise Invalid(t("base.nameEmpty"))
            if name[:255] != ds.name:
                ds.name = name[:255]
                await self._rt.perms.rename(str(ds.uuid), ds.name)
        if "description" in body:
            ds.description = str(body["description"] or "")
        if "icon" in body:
            ds.icon = str(body["icon"] or "📚")[:64]
        if "retrieval_config" in body:
            ds.retrieval_config = RetrievalConfig.normalize(body["retrieval_config"])
        if "enhancements" in body:
            ds.enhancements = {**normalize_enhancements(body["enhancements"])}
        if body.get("doc_form") not in (None, ds.doc_form):
            if await self._repo.stats([ds.uuid]):
                raise Invalid(t("base.formFixed"))
            ds.doc_form = body["doc_form"]
        if body.get("visibility") not in (None, ds.visibility):
            access.require_admin()
            ds.visibility = body["visibility"]
        if "set_id" in body and _set_uuid(body["set_id"]) != ds.set_uuid:
            access.require_admin()
            target = await KnowledgeSetService(self._s, self._rt).manageable(
                _set_uuid(body["set_id"]), access.p
            )
            ds.set_uuid = target.uuid
        if "permission" in body or "members" in body:
            raise Invalid(t("base.useSharing"))
        await self._s.flush()
        return ds

    async def delete(self, access: DatasetAccess) -> None:
        access.require_admin()
        ds = access.ds
        await self._rt.events.publish(self._s, self._rt, DatasetDeleted(ds))
        await self._repo.delete(ds)
        await self._rt.perms.cleanup(str(ds.uuid))

    async def list_fields(self, access: DatasetAccess) -> builtins.list[MetadataField]:
        return await self._repo.fields([access.ds.uuid])

    async def create_field(self, access: DatasetAccess, body: dict[str, Any]) -> MetadataField:
        access.require_admin()
        name = str(body.get("name") or "").strip()
        if not _FIELD_NAME.match(name):
            raise Invalid(t("field.badName"))
        if name in BUILTIN_FIELDS:
            raise Invalid(t("field.builtIn", name=name))
        ftype = body.get("type") or "string"
        options = [str(x).strip() for x in body.get("options") or [] if str(x).strip()]
        if ftype == "enum" and not options:
            raise Invalid(t("field.needOptions"))
        if name in {f.name for f in await self._repo.fields([access.ds.uuid])}:
            raise Conflict(t("field.taken", name=name))
        row = MetadataField(
            dataset_uuid=access.ds.uuid,
            name=name,
            type=ftype,
            description=str(body.get("description") or ""),
            options=options or None,
            multi=bool(body.get("multi", False)),
            llm_extract=bool(body.get("llm_extract", False)),
        )
        await self._repo.add_field(row)
        await self._rt.events.publish(
            self._s, self._rt, MetadataFieldDefined(access.ds.uuid, field_def(row))
        )
        return row

    async def delete_field(self, access: DatasetAccess, name: str) -> None:
        access.require_admin()
        if not await self._repo.drop_field(access.ds.uuid, name):
            raise NotFound(t("field.missing"))
