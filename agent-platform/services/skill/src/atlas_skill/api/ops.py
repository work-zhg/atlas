from __future__ import annotations

import asyncio
from typing import Annotated, Any
from uuid import UUID

from atlas_opsapi import (
    PREFIX,
    OperatorStamp,
    OpsGuard,
    OpsRoutes,
    Rejected,
    TenantLifecycle,
)
from atlas_tenancy import PurgeReport
from fastapi import APIRouter, Depends, FastAPI, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from starlette.datastructures import UploadFile as StarletteUploadFile

from ..check.package import ScanBlocked
from ..check.service import PackageCheck
from ..db.models import Base, Skill, SkillAudit, SkillVersion
from ..db.session import get_sessionmaker
from ..errors import Invalid
from ..i18n import t
from ..market.service import MarketService
from ..params import skill_config
from ..schemas import MarketSkillOut, MarketVersionOut
from ..settings import SkillSettings, get_settings
from ..store.layout import DRAFTS_PREFIX, PUBLISHED_PREFIX
from ..store.objects import StorageNotConfigured, make_storage
from ..versions.service import limits_of
from .deps import MarketServiceDep

__all__ = ["mount_ops"]

router = APIRouter(prefix=PREFIX, tags=["ops"])


async def _operator(request: Request) -> OperatorStamp:
    return await request.app.state.ops_guard.verify(request)


Operator = Annotated[OperatorStamp, Depends(_operator)]


class RevokeIn(BaseModel):
    reason: str = Field(min_length=1, max_length=4000)


@router.get("/market/skills", response_model=list[MarketSkillOut])
async def market(_: Operator, service: MarketServiceDep) -> list[MarketSkillOut]:
    return await service.listing()


@router.post("/market/skills", response_model=MarketVersionOut, status_code=201)
async def publish(op: Operator, request: Request, service: MarketServiceDep) -> MarketVersionOut:
    """表单：file（技能包 zip）。

    ★ 表单自己解析，不声明 File/Form 参数：FastAPI 会在依赖之前先把表单读完，验签时就拿不到原始
      请求体了（Stream consumed）。验签读过的请求体有缓存，之后再解析表单没问题。
    """
    form = await request.form()
    file = form.get("file")
    if not isinstance(file, StarletteUploadFile):
        raise Invalid(t("upload.missing"))
    limits = limits_of(service.settings)
    data = await file.read(limits.max_bytes + 1)
    if len(data) > limits.max_bytes:
        raise ScanBlocked("archive", [t("upload.tooLarge", max_bytes=limits.max_bytes)])
    row = await service.publish(PackageCheck.load_zip(data, limits), actor=op.who)
    await service.session.commit()
    return MarketVersionOut.model_validate(row, from_attributes=True)


@router.post("/market/skills/{slug}/versions/{version}/revoke", response_model=MarketVersionOut)
async def revoke(
    slug: str, version: int, body: RevokeIn, _: Operator, service: MarketServiceDep
) -> MarketVersionOut:
    row = await service.revoke(slug, version, reason=body.reason)
    await service.session.commit()
    return MarketVersionOut.model_validate(row, from_attributes=True)


def _storage(app: FastAPI, settings: SkillSettings) -> Any:
    storage = getattr(app.state, "storage", None)
    if storage is None:
        storage = make_storage(settings)
        app.state.storage = storage
    return storage


class SkillTenantLifecycle(TenantLifecycle):
    purge_order = (SkillAudit, SkillVersion, Skill)

    def __init__(self, app: FastAPI) -> None:
        super().__init__(get_sessionmaker(), base=Base)
        self._app = app

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        skills = params.get("skills")
        if skills is not None and (
            not isinstance(skills, list) or not all(isinstance(x, str) for x in skills)
        ):
            raise Rejected(t("install.notList"))
        if skills:
            await self.install(skills)

    async def install(self, refs: list[str]) -> list[str]:
        settings = get_settings()
        async with self._sessions() as session:
            service = MarketService(
                session=session, storage=_storage(self._app, settings), settings=settings
            )
            installed = await service.install_many(refs, actor=OperatorStamp().who)
            await session.commit()
        return [i.slug for i in installed]

    async def delete_external(self, tenant_uuid: UUID, budget: int) -> PurgeReport:
        report = PurgeReport()
        try:
            storage = _storage(self._app, get_settings())
        except StorageNotConfigured:
            return report
        async with self._sessions() as session:
            legacy = [
                key
                for key in await session.scalars(select(SkillVersion.storage_key))
                if not key.startswith(f"{tenant_uuid}/")
            ]
        prefixes = [
            f"{tenant_uuid}/{PUBLISHED_PREFIX}/",
            f"{tenant_uuid}/{DRAFTS_PREFIX}/",
            *legacy,
        ]

        def _delete() -> int:
            return sum(storage.delete_tree(prefix) for prefix in prefixes)

        deleted = await asyncio.to_thread(_delete)
        if deleted:
            report.deleted["object"] = deleted
        return report


def mount_ops(app: FastAPI) -> None:
    settings = get_settings()
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    app.state.ops_guard = guard = OpsGuard(key)
    OpsRoutes.mount(app, guard, SkillTenantLifecycle(app), config=skill_config())
    app.include_router(router)
