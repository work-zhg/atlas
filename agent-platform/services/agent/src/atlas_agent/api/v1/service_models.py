from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ...auth.authz import require
from ...auth.principal import Principal
from ...deps import NoticesDep, SessionDep, SettingsDep
from ...services.service_models import ServiceModelService, ServiceModelView

router = APIRouter(prefix="/service-models", tags=["service-models"])

Manager = Annotated[Principal, Depends(require("settings:manage"))]


class ServiceModelOut(BaseModel):
    purpose: str
    name: str
    without: str
    default_client_type: str
    default_client_code: str
    client_type: str | None = None
    client_code: str | None = None
    model: str | None = None
    ready: bool
    problem: str | None = None


class ServiceModelIn(BaseModel):
    client_type: str = Field(min_length=1, max_length=64)
    client_code: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=128)


def _out(v: ServiceModelView) -> ServiceModelOut:
    return ServiceModelOut(**v.__dict__)


@router.get("", response_model=list[ServiceModelOut])
async def list_service_models(
    _: Manager, session: SessionDep, settings: SettingsDep, notices: NoticesDep
) -> list[ServiceModelOut]:
    return [_out(v) for v in await ServiceModelService(session, settings, notices).list()]


@router.put("/{purpose}", response_model=ServiceModelOut)
async def set_service_model(
    purpose: str,
    body: ServiceModelIn,
    principal: Manager,
    session: SessionDep,
    settings: SettingsDep,
    notices: NoticesDep,
) -> ServiceModelOut:
    view = await ServiceModelService(session, settings, notices).set(
        purpose,
        client_type=body.client_type,
        client_code=body.client_code,
        model=body.model,
        actor=principal.uid,
    )
    await session.commit()
    return _out(view)


@router.delete("/{purpose}")
async def clear_service_model(
    purpose: str, _: Manager, session: SessionDep, settings: SettingsDep, notices: NoticesDep
) -> dict[str, bool]:
    await ServiceModelService(session, settings, notices).clear(purpose)
    await session.commit()
    return {"cleared": True}
