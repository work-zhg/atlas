from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header

from ..errors import Forbidden
from ..i18n import t
from ..schemas import (
    MarketInstallIn,
    MarketInstallReport,
    RevokedSkill,
    SkillCatalogItem,
    SkillVersionOut,
    SkillVersionsIn,
)
from .deps import MarketServiceDep, SkillServiceDep, verified_tenant

router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(verified_tenant)])


@router.get("/skills/catalog", response_model=list[SkillCatalogItem])
async def catalog(service: SkillServiceDep) -> list[SkillCatalogItem]:
    return await service.catalog()


@router.get("/skills/revoked", response_model=list[RevokedSkill])
async def revoked(service: SkillServiceDep) -> list[RevokedSkill]:
    return await service.revoked()


@router.get("/skills/{slug}/versions", response_model=list[SkillVersionOut])
async def versions(slug: str, service: SkillServiceDep) -> list[SkillVersionOut]:
    return await service.runtime_versions(slug)


@router.get("/skills/{slug}/versions/{version}", response_model=SkillVersionOut)
async def version(slug: str, version: int, service: SkillServiceDep) -> SkillVersionOut:
    return await service.runtime_version(slug, version)


@router.post("/skills/versions/batch", response_model=list[SkillVersionOut])
async def versions_batch(body: SkillVersionsIn, service: SkillServiceDep) -> list[SkillVersionOut]:
    """一次取多个技能版本（一个智能体装的技能、它和全部 SubAgent 引用的技能）。

    没有的不在结果里，不报 404：由调用方决定缺哪个该怎么说。
    """
    return await service.runtime_versions_of((r.slug, r.version) for r in body.refs)


CallerApp = Annotated[str, Header(alias="X-Caller-App")]


@router.post("/market/install", response_model=MarketInstallReport)
async def install_listed(
    body: MarketInstallIn, service: MarketServiceDep, caller: CallerApp = ""
) -> MarketInstallReport:
    """按清单从市场装进当前租户（slug = 最新的已发布版本）：一个装不上不影响别的，逐个说明原因；
    已经装过的版本不再装一遍。"""
    if caller not in service.settings.market_install_apps:
        raise Forbidden(t("access.cannotInstall", caller=caller or t("access.unknownCaller")))
    report = await service.install_listed(body.skills, actor=caller)
    await service.session.commit()
    return report
