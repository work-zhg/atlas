from __future__ import annotations

from functools import partial
from typing import Annotated
from uuid import UUID

from atlas_tenancy import TenantScope, parse_tenant
from fastapi import Depends, FastAPI, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.control import AccessControl, Principal
from ..db.session import get_session
from ..drafts.board import SkillBoard
from ..drafts.runner import CheckRunner
from ..drafts.service import DraftService
from ..errors import Forbidden, Unauthorized
from ..i18n import t
from ..market.service import MarketService
from ..settings import SkillSettings, get_settings
from ..store.objects import SkillStorage, StorageNotConfigured, make_storage
from ..versions.service import SkillService

__all__ = [
    "AccessDep",
    "CheckRunnerDep",
    "DraftServiceDep",
    "MarketServiceDep",
    "PrincipalDep",
    "SessionDep",
    "SkillBoardDep",
    "SkillServiceDep",
    "StorageDep",
    "app_storage",
    "current_principal",
    "require_any",
    "verified_tenant",
]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
SettingsDep = Annotated[SkillSettings, Depends(get_settings)]


def app_storage(app: FastAPI, settings: SkillSettings) -> SkillStorage:
    storage = getattr(app.state, "storage", None)
    if storage is None:
        storage = app.state.storage = make_storage(settings)
    return storage


def get_storage(request: Request, settings: SettingsDep) -> SkillStorage:
    try:
        return app_storage(request.app, settings)
    except StorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


StorageDep = Annotated[SkillStorage, Depends(get_storage)]


def get_skill_service(
    session: SessionDep, storage: StorageDep, settings: SettingsDep
) -> SkillService:
    return SkillService(session=session, storage=storage, settings=settings)


def get_market_service(
    session: SessionDep, storage: StorageDep, settings: SettingsDep
) -> MarketService:
    return MarketService(session=session, storage=storage, settings=settings)


SkillServiceDep = Annotated[SkillService, Depends(get_skill_service)]
MarketServiceDep = Annotated[MarketService, Depends(get_market_service)]


def get_access(request: Request) -> AccessControl:
    return request.app.state.access


AccessDep = Annotated[AccessControl, Depends(get_access)]


async def verified_tenant(request: Request, access: AccessDep) -> UUID:
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if tenant is None:
        raise Unauthorized(t("common.tenantHeaderMissing"))
    request.state.principal = await access.principal(request.headers, tenant)
    TenantScope.bind(tenant)
    return tenant


async def current_principal(
    request: Request, _: Annotated[UUID, Depends(verified_tenant)]
) -> Principal:
    principal: Principal | None = request.state.principal
    if principal is None:
        raise Unauthorized(t("common.signInFirst"))
    return principal


PrincipalDep = Annotated[Principal, Depends(current_principal)]


def get_board(session: SessionDep, storage: StorageDep, who: PrincipalDep) -> SkillBoard:
    return SkillBoard(session=session, storage=storage, who=who)


def get_draft_service(
    request: Request,
    session: SessionDep,
    storage: StorageDep,
    settings: SettingsDep,
    access: AccessDep,
    who: PrincipalDep,
) -> DraftService:
    return DraftService(
        session=session,
        storage=storage,
        settings=settings,
        who=who,
        names=partial(access.names, request.headers),
    )


def get_runner(request: Request) -> CheckRunner:
    return request.app.state.check_runner


SkillBoardDep = Annotated[SkillBoard, Depends(get_board)]
DraftServiceDep = Annotated[DraftService, Depends(get_draft_service)]
CheckRunnerDep = Annotated[CheckRunner, Depends(get_runner)]


def require_any(*ops: str):
    def dep(principal: PrincipalDep) -> Principal:
        if not principal.has_any(*ops):
            raise Forbidden(t("access.actionDenied"))
        return principal

    return dep
