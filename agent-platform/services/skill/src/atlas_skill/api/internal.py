"""给应用（Atlas）的内部接口：运行时用的只读接口（设计 §13.1），加上开通时按清单装技能。

    GET   /internal/skills/catalog | revoked | {slug}/versions[/{v}]   运行时读
    POST  /internal/skills/versions/batch                              按 (slug, 版本) 一次取多个
    POST  /internal/market/install    开通新租户时 Atlas 按自己的配置（setup.skills）从市场装

★ 只返回 published / disabled / revoked。待审查与被拒的上传在这里**不存在** ——
  运行时拿不到草稿，不是靠它自觉过滤，而是接口根本不给。
★ 装技能只认 settings.market_install_apps 里的应用（请求头 X-Caller-App）。
★ 只在内网可达：网关一律 404。内网免令牌（内网身份传递 §3），不再校验服务间令牌。
★ 要带 X-Tenant-Id：只看得到这个租户的技能（包括它从技能市场装的）。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header

from ..errors import Forbidden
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


#: 缺了按「未知应用」处理（403），不回 422
CallerApp = Annotated[str, Header(alias="X-Caller-App")]


@router.post("/market/install", response_model=MarketInstallReport)
async def install_listed(
    body: MarketInstallIn, service: MarketServiceDep, caller: CallerApp = ""
) -> MarketInstallReport:
    """按清单从市场装进当前租户（slug = 最新的已发布版本）：一个装不上不影响别的，逐个说明原因；
    已经装过的版本不再装一遍。"""
    if caller not in service.settings.market_install_apps:
        raise Forbidden(f"应用 {caller or '（未知）'} 不能替租户装技能")
    report = await service.install_listed(body.skills, actor=f"{caller}（开通租户）")
    await service.session.commit()
    return report
