"""模型市场的接口（c4-model/modelgateway/code-market.html · MarketRouter、MarketOpsRoutes）。

企业侧（/api/v1/market，登录态，经 API 网关）：
    GET    /market/models                 上架中的 + 本企业已添加的（包括后来下架的）；谁都能看
    POST   /market/adoptions              添加到本企业（选谁能选）；要模型管理员
    PATCH  /market/adoptions/{id}         改谁能选、在本企业停用 / 启用；要模型管理员
    DELETE /market/adoptions/{id}         移除；要模型管理员

运营侧（/ops/v1/market，只给运营中心：验运营签名，经系统代理转发）：
    GET        /market/providers（上架时选供应商）
    GET|POST   /market/models · GET|PUT|DELETE /market/models/{id}
    POST       /market/models/probe（保存前测试连接）· /market/models/{id}/probe
    POST       /market/models/{id}/delist|relist|disable|enable · /offer
    GET        /market/tenants/{t}/adoptions · PATCH|DELETE /market/tenants/{t}/adoptions/{id}

★ 上游（地址、密钥）只在运营侧返回，密钥只显示末 4 位；企业侧看不到上游。
★ 不给统计：添加了多少企业、调用了多少次都不在这里。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, TypedDict
from uuid import UUID

from atlas_opsapi import OperatorStamp
from atlas_tenancy import TenantScope
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import AccountService, ProbeResult
from ..auth import ManagerDep, OperatorDep
from ..db.models import (
    AdoptionSource,
    GwMarketAdoption,
    GwMarketModel,
    MarketStatus,
    Visibility,
)
from ..db.session import get_session
from ..keys import KeyService
from ..market import (
    STATUS_TEXT,
    Adoption,
    MarketInput,
    MarketService,
    TenantLimit,
    keys_to_refresh,
)
from ..registry import ModelRegistry
from ..shared.kernel import Egress, ModelCaps, Price
from .deps import KeysDep, PermsDep, SessionDep
from .schemas import CapsIO, PriceIO, ProbeOut, ProbeStepOut, ProviderOut
from .views import caps_from_io, caps_io, provider_out

__all__ = ["MarketOpsRoutes", "MarketRouter"]

MarketRouter = APIRouter(prefix="/api/v1/market", tags=["market"])


# ───────────────────────────── 视图


class LimitIO(BaseModel):
    rpm: int | None = Field(default=None, ge=1)
    concurrency: int | None = Field(default=None, ge=1)


class AdoptionOut(BaseModel):
    id: UUID
    visibility: Visibility
    enabled: bool
    source: AdoptionSource
    created_at: datetime
    #: 本企业生效的上限（运营人员单独调过就是调过的）
    limit: LimitIO
    limit_overridden: bool = False


class MarketModelOut(BaseModel):
    """企业看到的市场模型：没有上游。"""

    id: UUID
    name: str
    display_name: str
    description: str
    caps: CapsIO
    price: PriceIO
    status: MarketStatus
    status_text: str
    delist_reason: str | None = None
    #: 每个企业的默认上限
    limit: LimitIO
    #: 本企业添加了没有、怎么添加的
    adoption: AdoptionOut | None = None


class UpstreamOut(BaseModel):
    provider: str
    endpoints: dict[str, str]
    upstream_model: str
    egress: Egress
    first_content_timeout_s: int | None = None
    #: 参数写法（gw_param_style.code）
    param_style: str = "standard"
    #: 密钥末 4 位
    secret_masked: str | None = None
    checked_at: datetime | None = None
    check_error: str = ""


class OpsMarketModelOut(MarketModelOut):
    """运营人员看到的：多了上游、开通时默认添加。"""

    default_adopt: bool
    upstream: UpstreamOut
    created_at: datetime
    updated_by: str = ""


def _price_io(raw: dict[str, Any]) -> PriceIO:
    p = Price.from_json(raw)
    return PriceIO(input=p.input, cache_hit=p.cache_hit, output=p.output, cache_write=p.cache_write)


def _adoption_out(a: GwMarketAdoption, m: GwMarketModel) -> AdoptionOut:
    view = Adoption(m, a)
    limit = view.limit()
    return AdoptionOut(
        id=a.uuid,
        visibility=a.visibility,
        enabled=a.enabled,
        source=a.source,
        created_at=a.created_at,
        limit=LimitIO(rpm=limit.rpm, concurrency=limit.concurrency),
        limit_overridden=a.rpm_override is not None or a.concurrency_override is not None,
    )


def _model_out(m: GwMarketModel, adoption: GwMarketAdoption | None = None) -> MarketModelOut:
    return MarketModelOut(
        id=m.uuid,
        name=m.name,
        display_name=m.display_name or m.name,
        description=m.description,
        caps=caps_io(ModelCaps.from_json(m.caps)),
        price=_price_io(m.price),
        status=m.status,
        status_text=STATUS_TEXT[m.status],
        delist_reason=m.delist_reason,
        limit=LimitIO(rpm=m.rpm, concurrency=m.concurrency),
        adoption=_adoption_out(adoption, m) if adoption is not None else None,
    )


def _ops_out(m: GwMarketModel) -> OpsMarketModelOut:
    base = _model_out(m).model_dump()
    return OpsMarketModelOut(
        **base,
        default_adopt=m.default_adopt,
        upstream=UpstreamOut(
            provider=m.provider,
            endpoints=dict(m.endpoints or {}),
            upstream_model=m.upstream_model,
            egress=Egress(m.egress),
            first_content_timeout_s=m.first_content_timeout_s,
            param_style=m.param_style,
            secret_masked=f"…{m.secret_tail}" if m.secret_tail else None,
            checked_at=m.checked_at,
            check_error=m.check_error,
        ),
        created_at=m.created_at,
        updated_by=m.updated_by,
    )


# ───────────────────────────── 企业侧


class AdoptIn(BaseModel):
    market_model_id: UUID
    visibility: Visibility = "public"


class AdoptionPatch(BaseModel):
    visibility: Visibility | None = None
    enabled: bool | None = None


async def _refresh_keys(session: AsyncSession, keys: Any) -> None:
    """添加、停用、移除了市场模型：本企业勾选了它的 Key 重算有效模型。"""
    await keys.refresh_after(await keys_to_refresh(session))


@MarketRouter.get("/models", response_model=list[MarketModelOut])
async def market_models(_: OperatorDep, session: SessionDep) -> list[MarketModelOut]:
    svc = MarketService(session)
    adopted = {a.market_model_uuid: a for a in await svc.adoptions()}
    out = []
    for m in await svc.models():
        a = adopted.get(m.uuid)
        if m.status == "listed" or a is not None:
            out.append(_model_out(m, a))
    return out


@MarketRouter.post("/adoptions", response_model=MarketModelOut, status_code=201)
async def adopt(
    body: AdoptIn, operator: ManagerDep, session: SessionDep, perms: PermsDep, keys: KeysDep
) -> MarketModelOut:
    svc = MarketService(session, perms=perms)
    row = await svc.adopt(body.market_model_id, visibility=body.visibility, actor=operator.uid)
    await _refresh_keys(session, keys)
    return _model_out(await svc.model(row.market_model_uuid), row)


@MarketRouter.patch("/adoptions/{adoption_id}", response_model=MarketModelOut)
async def update_adoption(
    adoption_id: UUID,
    body: AdoptionPatch,
    operator: ManagerDep,
    session: SessionDep,
    perms: PermsDep,
    keys: KeysDep,
) -> MarketModelOut:
    svc = MarketService(session, perms=perms)
    row = await svc.update_adoption(
        adoption_id, visibility=body.visibility, enabled=body.enabled, actor=operator.uid
    )
    await _refresh_keys(session, keys)
    return _model_out(await svc.model(row.market_model_uuid), row)


@MarketRouter.delete("/adoptions/{adoption_id}")
async def remove_adoption(
    adoption_id: UUID, operator: ManagerDep, session: SessionDep, perms: PermsDep, keys: KeysDep
) -> dict[str, bool]:
    await MarketService(session, perms=perms).remove(adoption_id, actor=operator.uid)
    await _refresh_keys(session, keys)
    return {"removed": True}


# ───────────────────────────── 运营侧


class MarketModelIn(BaseModel):
    """上架、编辑。name 只在上架时给，之后不能改。"""

    name: str = Field(default="", max_length=128)
    display_name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=2000)
    caps: CapsIO | None = None
    price: PriceIO = Field(default_factory=PriceIO)
    provider: str = Field(min_length=1, max_length=64)
    endpoints: dict[str, str]
    upstream_model: str = Field(min_length=1, max_length=200)
    #: 不传 = 不改；空串 = 清掉（自部署可以没有密钥）
    secret: str | None = None
    egress: Egress = Egress.DIRECT
    first_content_timeout_s: int | None = Field(default=None, ge=1, le=600)
    #: 参数写法（编码）；不填 = 供应商的默认写法
    param_style: str = Field(default="", max_length=64)
    default_adopt: bool = False
    limit: LimitIO = Field(default_factory=LimitIO)


class MarketModelPatch(BaseModel):
    """编辑：只改传了的字段。名字不能改；secret 传空串 = 清掉。"""

    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    caps: CapsIO | None = None
    price: PriceIO | None = None
    provider: str | None = Field(default=None, min_length=1, max_length=64)
    endpoints: dict[str, str] | None = None
    upstream_model: str | None = Field(default=None, min_length=1, max_length=200)
    secret: str | None = None
    egress: Egress | None = None
    #: 传 null = 用默认的超时
    first_content_timeout_s: int | None = Field(default=None, ge=1, le=600)
    param_style: str | None = Field(default=None, max_length=64)
    default_adopt: bool | None = None
    limit: LimitIO | None = None

    def onto(self, m: GwMarketModel) -> MarketModelIn:
        """现在的配置 + 传了的字段 → 完整的一份，和上架走同样的校验。"""
        now = {
            "display_name": m.display_name or m.name,
            "description": m.description,
            "price": _price_io(m.price),
            "provider": m.provider,
            "endpoints": dict(m.endpoints or {}),
            "upstream_model": m.upstream_model,
            "egress": m.egress,
            "first_content_timeout_s": m.first_content_timeout_s,
            "param_style": m.param_style,
            "default_adopt": m.default_adopt,
            "limit": LimitIO(rpm=m.rpm, concurrency=m.concurrency),
        }
        sent = {k: getattr(self, k) for k in self.model_fields_set}
        if "caps" not in sent:
            sent["caps"] = caps_io(ModelCaps.from_json(m.caps))
        keep_null = ("first_content_timeout_s", "caps")
        return MarketModelIn.model_validate(
            now | {k: v for k, v in sent.items() if v is not None or k in keep_null}
        )


class DelistIn(BaseModel):
    reason: str = Field(default="", max_length=200)


class OfferIn(BaseModel):
    tenants: list[UUID] = Field(min_length=1, max_length=1000)


class OfferedOut(TypedDict):
    """提供给了几个企业；skipped：已经添加过的。"""

    added: int
    skipped: int


def _input(body: MarketModelIn) -> MarketInput:
    return MarketInput(
        display_name=body.display_name.strip(),
        provider=body.provider,
        endpoints=body.endpoints,
        upstream_model=body.upstream_model.strip(),
        secret=body.secret,
        description=body.description,
        caps=caps_from_io(body.caps) if body.caps is not None else None,
        param_style=body.param_style.strip(),
        price=Price(
            body.price.input or Decimal(0),
            body.price.cache_hit or Decimal(0),
            body.price.output or Decimal(0),
            body.price.cache_write,
        ),
        egress=body.egress,
        first_content_timeout_s=body.first_content_timeout_s,
        default_adopt=body.default_adopt,
        limit=TenantLimit(body.limit.rpm, body.limit.concurrency),
    )


def _probe_out(result: ProbeResult) -> ProbeOut:
    return ProbeOut(
        ok=result.ok,
        steps=[ProbeStepOut(name=s.name, ok=s.ok, message=s.message) for s in result.steps],
        upstream_models=result.upstream_models,
        balance=result.balance,
    )


PlatformSession = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _service(request: Request, session: AsyncSession) -> MarketService:
    st = request.app.state
    accounts = AccountService(
        session, secrets=st.secrets, catalog=st.catalog, guard=st.guard, health=st.health
    )
    return MarketService(session, perms=st.perms, secrets=st.secrets, accounts=accounts)


async def _ops_stamp(request: Request) -> OperatorStamp:
    """先验运营中心的签名（app.state.ops_guard，api/app.py 挂运营接口时放上去）。"""
    return await request.app.state.ops_guard.verify(request)


Stamp = Annotated[OperatorStamp, Depends(_ops_stamp)]


class MarketOpsRoutes:
    """运营侧（/ops/v1/market）：运营中心经系统代理调，先验运营签名。"""

    @staticmethod
    def router() -> APIRouter:
        """运营侧：挂在 /ops/v1 下，每个请求先验运营签名。"""
        r = APIRouter(prefix="/ops/v1/market", tags=["ops-market"])

        @r.get("/providers", response_model=list[ProviderOut])
        async def providers(_: Stamp, request: Request) -> Any:
            return [provider_out(s) for s in request.app.state.catalog.providers()]

        @r.get("/models", response_model=list[OpsMarketModelOut])
        async def list_models(_: Stamp, request: Request, session: PlatformSession) -> Any:
            return [_ops_out(m) for m in await _service(request, session).models()]

        @r.post("/models", response_model=OpsMarketModelOut, status_code=201)
        async def create_model(
            body: MarketModelIn, stamp: Stamp, request: Request, session: PlatformSession
        ) -> Any:
            row = await _service(request, session).create(body.name, _input(body), actor=stamp.who)
            return _ops_out(row)

        @r.post("/models/probe", response_model=ProbeOut)
        async def probe_draft(
            body: MarketModelIn, _: Stamp, request: Request, session: PlatformSession
        ) -> Any:
            client = request.app.state.probe_client
            return _probe_out(await _service(request, session).probe_draft(_input(body), client))

        @r.get("/models/{model_id}", response_model=OpsMarketModelOut)
        async def get_model(
            model_id: UUID, _: Stamp, request: Request, session: PlatformSession
        ) -> Any:
            return _ops_out(await _service(request, session).model(model_id))

        @r.patch("/models/{model_id}", response_model=OpsMarketModelOut)
        async def update_model(
            model_id: UUID,
            body: MarketModelPatch,
            stamp: Stamp,
            request: Request,
            session: PlatformSession,
        ) -> Any:
            svc = _service(request, session)
            data = _input(body.onto(await svc.model(model_id)))
            row = await svc.update(model_id, data, actor=stamp.who)
            return _ops_out(row)

        @r.delete("/models/{model_id}")
        async def delete_model(
            model_id: UUID, stamp: Stamp, request: Request, session: PlatformSession
        ) -> dict[str, bool]:
            await _service(request, session).delete(model_id, actor=stamp.who)
            return {"deleted": True}

        @r.post("/models/{model_id}/probe", response_model=ProbeOut)
        async def probe(
            model_id: UUID, _: Stamp, request: Request, session: PlatformSession
        ) -> Any:
            svc = _service(request, session)
            row = await svc.model(model_id)
            return _probe_out(await svc.probe(row, request.app.state.probe_client))

        async def _status(
            model_id: UUID,
            status: MarketStatus,
            stamp: Any,
            request: Request,
            session: AsyncSession,
            reason: str = "",
        ) -> OpsMarketModelOut:
            row = await _service(request, session).set_status(
                model_id, status, reason=reason, actor=stamp.who
            )
            return _ops_out(row)

        @r.post("/models/{model_id}/delist", response_model=OpsMarketModelOut)
        async def delist(
            model_id: UUID, body: DelistIn, stamp: Stamp, request: Request, session: PlatformSession
        ) -> Any:
            return await _status(model_id, "delisted", stamp, request, session, body.reason)

        @r.post("/models/{model_id}/relist", response_model=OpsMarketModelOut)
        async def relist(
            model_id: UUID, stamp: Stamp, request: Request, session: PlatformSession
        ) -> Any:
            return await _status(model_id, "listed", stamp, request, session)

        @r.post("/models/{model_id}/disable", response_model=OpsMarketModelOut)
        async def disable(
            model_id: UUID, stamp: Stamp, request: Request, session: PlatformSession
        ) -> Any:
            return await _status(model_id, "disabled", stamp, request, session)

        @r.post("/models/{model_id}/enable", response_model=OpsMarketModelOut)
        async def enable(
            model_id: UUID, stamp: Stamp, request: Request, session: PlatformSession
        ) -> Any:
            return await _status(model_id, "listed", stamp, request, session)

        @r.post("/models/{model_id}/offer")
        async def offer(
            model_id: UUID, body: OfferIn, stamp: Stamp, request: Request, session: PlatformSession
        ) -> OfferedOut:
            added = await _service(request, session).offer(model_id, body.tenants, actor=stamp.who)
            return {"added": added, "skipped": len(set(body.tenants)) - added}

        @r.get("/tenants/{tenant_id}/adoptions", response_model=list[MarketModelOut])
        async def tenant_adoptions(
            tenant_id: UUID, _: Stamp, request: Request, session: PlatformSession
        ) -> Any:
            views = await _service(request, session).tenant_views(tenant_id)
            return [_model_out(v.market, v.adoption) for v in views]

        @r.patch("/tenants/{tenant_id}/adoptions/{adoption_id}", response_model=MarketModelOut)
        async def set_limit(
            tenant_id: UUID,
            adoption_id: UUID,
            body: LimitIO,
            stamp: Stamp,
            request: Request,
            session: PlatformSession,
        ) -> Any:
            view = await _service(request, session).set_limit(
                tenant_id, adoption_id, TenantLimit(body.rpm, body.concurrency), actor=stamp.who
            )
            return _model_out(view.market, view.adoption)

        @r.delete("/tenants/{tenant_id}/adoptions/{adoption_id}")
        async def revoke(
            tenant_id: UUID,
            adoption_id: UUID,
            stamp: Stamp,
            request: Request,
            session: PlatformSession,
        ) -> dict[str, bool]:
            await _service(request, session).revoke(tenant_id, adoption_id, actor=stamp.who)
            # 这个企业勾选了它的 Key 马上重算有效模型（不等定时任务）
            st = request.app.state
            with TenantScope.enter(tenant_id):
                keys = KeyService(
                    session, ModelRegistry(session, st.perms), st.subjects, st.secrets
                )
                await keys.refresh_after(await keys_to_refresh(session))
            return {"revoked": True}

        return r
