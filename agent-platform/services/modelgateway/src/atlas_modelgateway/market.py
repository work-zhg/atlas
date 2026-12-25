from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_opsapi import SetupContext, SetupItem, SetupOutcome
from atlas_tenancy import TenantScope
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .accounts import AccountInput, AccountService, probe_interface
from .audit import AuditLog
from .db.models import (
    AdoptionSource,
    GwApiKey,
    GwMarketAdoption,
    GwMarketModel,
    MarketStatus,
    Visibility,
)
from .errors import Conflict, Invalid, NotFound
from .kms import KmsSecret, ModelSecrets
from .market_repository import MarketRepository
from .notify import ConfigNotifier
from .perms import Permissions
from .registry import MODEL_NAME_PATTERN, check_caps, default_style
from .shared.kernel import (
    AccountRef,
    Egress,
    Format,
    ModelCaps,
    PlainSecret,
    Price,
    Secret,
)
from .styles import StyleService

__all__ = [
    "Adoption",
    "DefaultAdoption",
    "MarketInput",
    "MarketNames",
    "MarketService",
    "TenantLimit",
    "market_account",
]

logger = logging.getLogger(__name__)

STATUS_TEXT: dict[MarketStatus, str] = {
    "listed": "上架中",
    "delisted": "已下架",
    "disabled": "已停用",
}


@dataclass(frozen=True)
class TenantLimit:
    rpm: int | None = None
    concurrency: int | None = None


@dataclass(frozen=True)
class Adoption:
    market: GwMarketModel
    adoption: GwMarketAdoption
    origin: str = field(default="market", init=False)

    @property
    def uuid(self) -> UUID:
        return self.market.uuid

    @property
    def tenant_uuid(self) -> UUID:
        return self.adoption.tenant_uuid

    @property
    def name(self) -> str:
        return self.market.name

    @property
    def display_name(self) -> str:
        return self.market.display_name or self.market.name

    @property
    def description(self) -> str:
        return self.market.description

    @property
    def caps(self) -> dict[str, Any]:
        return self.market.caps

    @property
    def price(self) -> dict[str, Any]:
        return self.market.price

    @property
    def visibility(self) -> Visibility:
        return self.adoption.visibility

    @property
    def enabled(self) -> bool:
        return self.adoption.enabled and self.market.status != "disabled"

    def limit(self) -> TenantLimit:
        a, m = self.adoption, self.market
        return TenantLimit(
            rpm=a.rpm_override if a.rpm_override is not None else m.rpm,
            concurrency=(
                a.concurrency_override if a.concurrency_override is not None else m.concurrency
            ),
        )


def market_account(row: GwMarketModel, secrets: ModelSecrets) -> AccountRef:
    known = {f.value for f in Format}
    secret: Secret = KmsSecret(secrets.kms, row.secret_kms) if row.secret_kms else PlainSecret("")
    return AccountRef(
        uuid=row.uuid,
        provider=row.provider,
        endpoints={Format(k): v for k, v in (row.endpoints or {}).items() if v and k in known},
        secret=secret,
        egress=Egress(row.egress),
        first_content_timeout_s=float(row.first_content_timeout_s)
        if row.first_content_timeout_s
        else None,
        enabled=row.status != "disabled",
    )


class MarketNames:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = MarketRepository(session)

    async def market(self, name: str) -> GwMarketModel | None:
        return await self.repo.by_name(name)

    async def check_market_name(self, name: str) -> None:
        if await self.market(name) is not None:
            raise Conflict(f"模型市场里已经有 {name} 了")
        if await self.repo.used_by_tenants(name):
            raise Conflict(f"有企业自己登记了叫 {name} 的模型：模型名全平台唯一，换一个名字")

    async def check_tenant_name(self, name: str) -> None:
        if await self.market(name) is not None:
            raise Conflict(f"{name} 是模型市场里的模型名：模型名全平台唯一，换一个名字")


@dataclass(frozen=True)
class MarketInput:
    display_name: str
    provider: str
    endpoints: dict[str, str]
    upstream_model: str
    secret: str | None
    description: str = ""
    caps: ModelCaps | None = None
    param_style: str = ""
    price: Price = field(default_factory=Price)
    egress: str = "direct"
    first_content_timeout_s: int | None = None
    default_adopt: bool = False
    limit: TenantLimit = field(default_factory=TenantLimit)


class MarketService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        perms: Permissions | None = None,
        secrets: ModelSecrets | None = None,
        accounts: AccountService | None = None,
    ) -> None:
        self.session = session
        self.perms = perms
        self.secrets = secrets
        self.accounts = accounts
        self.names = MarketNames(session)
        self.repo = MarketRepository(session)

    async def models(self, *, statuses: Sequence[str] | None = None) -> list[GwMarketModel]:
        return await self.repo.models(statuses=statuses)

    async def model(self, uuid: UUID) -> GwMarketModel:
        row = await self.repo.model(uuid)
        if row is None:
            raise NotFound("市场里没有这个模型")
        return row

    async def adoptions(self) -> list[GwMarketAdoption]:
        return await self.repo.adoptions()

    async def views(self) -> list[Adoption]:
        adoptions = await self.adoptions()
        if not adoptions:
            return []
        ids = [a.market_model_uuid for a in adoptions]
        models = {m.uuid: m for m in await self.repo.models(uuids=ids)}
        return [
            Adoption(models[a.market_model_uuid], a)
            for a in adoptions
            if a.market_model_uuid in models
        ]

    async def adopters(self, model_uuid: UUID) -> list[GwMarketAdoption]:
        return await self.repo.adopters(model_uuid)

    async def adopt(
        self,
        model_uuid: UUID,
        *,
        visibility: Visibility = "public",
        source: AdoptionSource = "TENANT",
        actor: str,
    ) -> GwMarketAdoption:
        model = await self.model(model_uuid)
        if not model.adoptable:
            raise Conflict(
                f"{model.display_name or model.name} {STATUS_TEXT[model.status]}，不能添加"
            )
        if visibility not in ("public", "private"):
            raise Invalid("谁能选只能是全员可选或授权后可选")
        found = await self.repo.adoption(model_uuid=model_uuid)
        if found is not None:
            raise Conflict("本企业已经添加过这个模型了")
        if model.name in await self.repo.own_names():
            raise Conflict(f"本企业已经有叫 {model.name} 的模型了：先把自己那个改掉或删掉")
        (row,) = await self._add([model], visibility=visibility, source=source, actor=actor)
        if visibility == "private" and self.perms is not None:
            await self.perms.register(model.name, model.display_name or model.name, actor)
        return row

    async def _add(
        self,
        models: Sequence[GwMarketModel],
        *,
        visibility: Visibility,
        source: AdoptionSource,
        actor: str,
    ) -> list[GwMarketAdoption]:
        rows = [
            GwMarketAdoption(
                market_model_uuid=m.uuid,
                visibility=visibility,
                enabled=True,
                source=source,
                created_by=actor,
            )
            for m in models
        ]
        await self.repo.add_adoptions(rows)
        for m in models:
            AuditLog.record(
                self.session,
                actor=actor,
                action="market.adopt",
                target=f"model:{m.name}",
                source=source,
            )
            self._changed_in_tenant(m.name)
        return rows

    async def adoption(self, uuid: UUID) -> tuple[GwMarketAdoption, GwMarketModel]:
        row = await self.repo.adoption(uuid=uuid)
        if row is None:
            raise NotFound("本企业没有添加这个模型")
        model = await self.model(row.market_model_uuid)
        return row, model

    async def update_adoption(
        self,
        uuid: UUID,
        *,
        visibility: Visibility | None = None,
        enabled: bool | None = None,
        actor: str,
    ) -> GwMarketAdoption:
        row, model = await self.adoption(uuid)
        if visibility is not None:
            if visibility not in ("public", "private"):
                raise Invalid("谁能选只能是全员可选或授权后可选")
            if visibility == "private" and row.visibility != "private" and self.perms is not None:
                await self.perms.register(model.name, model.display_name or model.name, actor)
            row.visibility = visibility
        if enabled is not None:
            row.enabled = enabled
        AuditLog.record(
            self.session,
            actor=actor,
            action="market.adoption.update",
            target=f"model:{model.name}",
            visibility=row.visibility,
            enabled=row.enabled,
        )
        self._changed_in_tenant(model.name)
        return row

    async def remove(self, uuid: UUID, *, actor: str, action: str = "market.remove") -> None:
        row, model = await self.adoption(uuid)
        await self.session.delete(row)
        await self.session.flush()
        if self.perms is not None:
            try:
                await self.perms.remove(model.name)
            except Exception:
                logger.warning(
                    "删 %s 的数据对象失败（授权后可选时才有）", model.name, exc_info=True
                )
        AuditLog.record(self.session, actor=actor, action=action, target=f"model:{model.name}")
        self._changed_in_tenant(model.name)

    async def adopt_defaults(self, *, source: AdoptionSource, actor: str) -> list[GwMarketModel]:
        done = {a.market_model_uuid for a in await self.adoptions()}
        own = await self.repo.own_names()
        added = []
        for m in await self.models(statuses=("listed",)):
            if not m.default_adopt or m.uuid in done:
                continue
            if m.name in own:
                logger.warning("企业已经有叫 %s 的模型，默认添加跳过它", m.name)
                continue
            added.append(m)
        await self._add(added, visibility="public", source=source, actor=actor)
        return added

    def _changed_in_tenant(self, name: str) -> None:
        ConfigNotifier.mark(self.session, tenant_changed=True)
        self.session.info.setdefault("market_keys", set()).add(name)

    async def create(self, name: str, data: MarketInput, *, actor: str) -> GwMarketModel:
        name = name.strip()
        if not MODEL_NAME_PATTERN.match(name):
            raise Invalid("模型名只能用字母、数字和 . _ : / -，以字母或数字开头，最长 128 个字符")
        await self.names.check_market_name(name)
        endpoints = self._validate(data, creating=True)
        await StyleService(self.session).check_exists(
            data.param_style or default_style(data.provider)
        )
        row = GwMarketModel(
            name=name,
            created_by=actor,
            updated_by=actor,
            provider=data.provider,
            endpoints=endpoints,
            upstream_model=data.upstream_model.strip()[:200] or name,
        )
        self._apply(row, data, endpoints)
        if data.secret:
            await self._set_secret(row, data.secret)
        await self.repo.add_model(row)
        _platform_log(actor, "market.create", name)
        return row

    async def update(self, uuid: UUID, data: MarketInput, *, actor: str) -> GwMarketModel:
        row = await self.model(uuid)
        endpoints = self._validate(data, creating=False)
        await StyleService(self.session).check_exists(
            data.param_style or default_style(data.provider)
        )
        self._apply(row, data, endpoints)
        row.provider = data.provider
        row.upstream_model = data.upstream_model.strip()[:200] or row.name
        if data.secret is not None:
            if data.secret:
                await self._set_secret(row, data.secret)
            else:
                row.secret_kms, row.secret_tail = None, ""
        row.updated_by = actor
        _platform_log(actor, "market.update", row.name)
        await self._changed_for_adopters(row)
        await self._clear_issue(row)
        return row

    async def set_status(
        self, uuid: UUID, status: MarketStatus, *, reason: str = "", actor: str
    ) -> GwMarketModel:
        row = await self.model(uuid)
        if status not in STATUS_TEXT:
            raise Invalid("状态只能是上架中、已下架、已停用")
        row.mark(status, reason)
        row.updated_by = actor
        _platform_log(actor, f"market.{status}", row.name, reason=reason)
        await self._changed_for_adopters(row)
        return row

    async def delete(self, uuid: UUID, *, actor: str) -> None:
        row = await self.model(uuid)
        if await self.adopters(uuid):
            raise Conflict("还有企业添加了这个模型：先撤回或等企业移除，再删除")
        await self.session.delete(row)
        _platform_log(actor, "market.delete", row.name)

    async def offer(self, uuid: UUID, tenants: Sequence[UUID], *, actor: str) -> int:
        model = await self.model(uuid)
        if not model.adoptable:
            raise Conflict(f"{model.name} {STATUS_TEXT[model.status]}，不能提供给企业")
        added = 0
        # 逐个：每个企业进入自己的租户上下文、各自一个保存点，一家撞名不影响别家
        for tenant in dict.fromkeys(tenants):
            with TenantScope.enter(tenant):
                try:
                    async with self.session.begin_nested():
                        await self.adopt(uuid, source="OPS_OFFER", actor=actor)
                    added += 1
                except Conflict as exc:
                    logger.info("提供 %s 给企业 %s 跳过：%s", model.name, tenant, exc.message)
        return added

    async def tenant_views(self, tenant: UUID) -> list[Adoption]:
        with TenantScope.enter(tenant):
            return await self.views()

    async def set_limit(
        self, tenant: UUID, adoption: UUID, limit: TenantLimit, *, actor: str
    ) -> Adoption:
        _check_limit(limit)
        with TenantScope.enter(tenant):
            row, model = await self.adoption(adoption)
            row.rpm_override, row.concurrency_override = limit.rpm, limit.concurrency
            AuditLog.record(
                self.session,
                actor=actor,
                action="market.limit",
                target=f"model:{model.name}",
                rpm=limit.rpm,
                concurrency=limit.concurrency,
            )
            ConfigNotifier.mark(self.session, tenant=tenant, tenant_changed=True)
            await self.session.flush()
            return Adoption(model, row)

    async def revoke(self, tenant: UUID, adoption: UUID, *, actor: str) -> None:
        with TenantScope.enter(tenant):
            await self.remove(adoption, actor=actor, action="market.revoke")
            await self.session.flush()

    async def probe(self, row: GwMarketModel, client: Any) -> Any:
        assert self.accounts is not None and self.secrets is not None
        ref = market_account(row, self.secrets)
        result = await self.accounts.probe(
            ref,
            client,
            upstream_model=row.upstream_model,
            interface=probe_interface(ModelCaps.from_json(row.caps)),
        )
        from datetime import UTC, datetime

        row.checked_at = datetime.now(UTC)
        row.check_error = (
            ""
            if result.ok
            else "；".join(f"{s.name}：{s.message}" for s in result.steps if not s.ok)[:1000]
        )
        if result.ok:
            await self._clear_issue(row)
        return result

    async def _clear_issue(self, row: GwMarketModel) -> None:
        if self.accounts is not None:
            await self.accounts.health.clear(row.uuid)

    async def probe_draft(self, data: MarketInput, client: Any) -> Any:
        assert self.accounts is not None
        endpoints = self._validate(data, creating=True)
        known = {f.value for f in Format}
        ref = AccountRef(
            uuid=UUID(int=0),
            provider=data.provider,
            endpoints={Format(k): v for k, v in endpoints.items() if k in known},
            secret=PlainSecret(data.secret or ""),
            egress=Egress(data.egress),
            first_content_timeout_s=None,
            enabled=True,
        )
        return await self.accounts.probe(
            ref,
            client,
            upstream_model=data.upstream_model or None,
            interface=probe_interface(data.caps or ModelCaps()),
        )

    def _validate(self, data: MarketInput, *, creating: bool) -> dict[str, str]:
        _check_limit(data.limit)
        if not data.upstream_model.strip():
            raise Invalid("上游模型名不能为空")
        if data.egress not in ("direct", "proxy"):
            raise Invalid("出网方式只能是直连或经出网代理")
        assert self.accounts is not None, "上架、编辑市场模型要带上账号服务（校验上游）"
        return self.accounts._validate(
            AccountInput(
                name=data.display_name or "市场模型",
                provider=data.provider,
                endpoints=data.endpoints,
                secret=data.secret,
                egress=data.egress,
            ),
            creating=creating,
        )

    @staticmethod
    def _apply(row: GwMarketModel, data: MarketInput, endpoints: dict[str, str]) -> None:
        caps = data.caps or ModelCaps()
        check_caps(caps, accounts=set())
        row.display_name = (data.display_name or row.name)[:100]
        row.description = data.description
        row.caps = caps.to_json()
        row.param_style = data.param_style or default_style(data.provider)
        row.price = data.price.to_json()
        row.endpoints = endpoints
        row.egress = data.egress
        row.first_content_timeout_s = data.first_content_timeout_s
        row.default_adopt = data.default_adopt
        row.rpm, row.concurrency = data.limit.rpm, data.limit.concurrency

    async def _set_secret(self, row: GwMarketModel, secret: str) -> None:
        assert self.secrets is not None
        row.secret_kms = await self.secrets.seal_account(secret)
        row.secret_tail = secret[-4:]

    async def _changed_for_adopters(self, row: GwMarketModel) -> None:
        for a in await self.adopters(row.uuid):
            ConfigNotifier.mark(self.session, tenant=a.tenant_uuid, tenant_changed=True)


def _platform_log(actor: str, action: str, target: str, **detail: Any) -> None:
    logger.info("模型市场：%s %s（%s）%s", action, target, actor, detail or "")


def _check_limit(limit: TenantLimit) -> None:
    for v in (limit.rpm, limit.concurrency):
        if v is not None and v < 1:
            raise Invalid("上限至少是 1（不限就留空）")


async def keys_to_refresh(session: AsyncSession) -> list[GwApiKey]:
    names = session.info.pop("market_keys", set())
    if not names:
        return []
    out: list[GwApiKey] = []
    for key in await session.scalars(select(GwApiKey)):
        if set(key.models or []) & names:
            out.append(key)
    return out


class DefaultAdoption(SetupItem):
    code = "default_models"
    name = "默认模型"
    description = "添加模型市场里标了「开通时默认添加」的模型，全员可选"

    def __init__(self, sessions: Any) -> None:
        self._sessions = sessions

    async def run(self, ctx: SetupContext) -> SetupOutcome:
        async with self._sessions() as session:
            svc = MarketService(session)
            added = await svc.adopt_defaults(source="OPEN_DEFAULT", actor="运营中心（开通租户）")
            await session.commit()
            await ConfigNotifier.flush(session)
        if not added:
            done = await _adopted_defaults(self._sessions)
            if done:
                return SetupOutcome.done(self.code, "、".join(done))
            return SetupOutcome.skipped(self.code, "模型市场里没有开通时默认添加的模型")
        return SetupOutcome.done(self.code, "、".join(m.display_name or m.name for m in added))


async def _adopted_defaults(sessions: Any) -> list[str]:
    async with sessions() as session:
        views = await MarketService(session).views()
    return [v.display_name for v in views if v.market.default_adopt]


async def delete_adoptions_of(session: AsyncSession, model_uuid: UUID) -> None:
    await MarketRepository(session).delete_adoptions_of(model_uuid)
