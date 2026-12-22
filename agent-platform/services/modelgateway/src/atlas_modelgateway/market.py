"""模型市场（c4-model/modelgateway/code-market.html）：平台提供给企业的模型。

    市场模型   运营人员在运营中心上架：名字、能力、价格、每个企业的上限，以及只有平台知道的上游
              （一条：供应商、地址、上游模型名、密钥、出网方式）。不属于任何租户
    添加       企业的模型管理员把它加到本企业（或开通时默认添加、运营人员提供）。只是引用：
              上游不拷贝进企业，换上游、停用改一处，所有添加了它的企业马上生效
    下架       不再给新企业，已添加的照常用
    停用       所有企业马上不能用（可恢复）
    撤回       运营人员收回某个企业的添加

★ 模型名全平台唯一（MarketNames）：一个名字在任何企业里只指向一个模型，网关按名字找不会有歧义。
★ 企业里市场模型和自己登记的模型放在同一张表里（ModelRegistry.catalog），Key、授权、模型列表
  都一样对待；不同只在：上游看不到、能力和价格改不了、按企业限流（网关的 MarketLimiter）。
★ 改了市场模型：递增所有添加了它的企业的配置版本，网关重新加载这些企业的配置。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_opsapi import SetupContext, SetupItem, SetupOutcome
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import audit, notify
from .accounts import AccountInput, AccountService, probe_interface
from .db.models import GwApiKey, GwMarketAdoption, GwMarketModel, GwModel
from .errors import Conflict, Invalid, NotFound
from .kms import KmsSecret, ModelSecrets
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
    "DefaultModelsItem",
    "MarketInput",
    "MarketLimit",
    "MarketNames",
    "MarketService",
    "MarketView",
    "market_account",
]

logger = logging.getLogger(__name__)

STATUS_TEXT = {"listed": "上架中", "delisted": "已下架", "disabled": "已停用"}


@dataclass(frozen=True)
class MarketLimit:
    """给一个企业的上限：每分钟最多几次、同时最多几个请求；None = 不限。"""

    rpm: int | None = None
    concurrency: int | None = None


@dataclass(frozen=True)
class MarketView:
    """企业添加的一个市场模型，投影成和企业自己的模型一样的样子（只读）：Key、授权、模型列表、
    内部目录都按它的名字、能力、可见范围、启用来判断。"""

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
    def visibility(self) -> str:
        return self.adoption.visibility

    @property
    def enabled(self) -> bool:
        """本企业没停用，市场也没停用。下架的照常用。"""
        return self.adoption.enabled and self.market.status != "disabled"

    def limit(self) -> MarketLimit:
        a, m = self.adoption, self.market
        return MarketLimit(
            rpm=a.rpm_override if a.rpm_override is not None else m.rpm,
            concurrency=(
                a.concurrency_override if a.concurrency_override is not None else m.concurrency
            ),
        )


def market_account(row: GwMarketModel, secrets: ModelSecrets) -> AccountRef:
    """市场模型的上游，按账号的样子给网关和测试连接用（密钥用到时才解）。"""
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


# ───────────────────────────── 名字


class MarketNames:
    """模型名全平台唯一：市场模型和任何企业自己登记的模型都不能重名。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def market(self, name: str) -> GwMarketModel | None:
        return await self.session.scalar(select(GwMarketModel).where(GwMarketModel.name == name))

    async def check_market_name(self, name: str) -> None:
        """上架前：市场里没有、也没有任何企业登记了同名的模型。"""
        if await self.market(name) is not None:
            raise Conflict(f"模型市场里已经有 {name} 了")
        with TenantScope.system(SystemReason.OPS):
            taken = await self.session.scalar(
                select(func.count()).select_from(GwModel).where(GwModel.name == name)
            )
        if taken:
            raise Conflict(f"有企业自己登记了叫 {name} 的模型：模型名全平台唯一，换一个名字")

    async def check_tenant_name(self, name: str) -> None:
        """企业登记模型前：不能和市场里的模型重名。"""
        if await self.market(name) is not None:
            raise Conflict(f"{name} 是模型市场里的模型名：模型名全平台唯一，换一个名字")


# ───────────────────────────── 服务


@dataclass(frozen=True)
class MarketInput:
    """上架、编辑市场模型。secret：None = 不改（编辑时）；空串 = 清掉（自部署可以没有密钥）。"""

    display_name: str
    provider: str
    endpoints: dict[str, str]
    upstream_model: str
    secret: str | None
    description: str = ""
    caps: ModelCaps | None = None
    #: 参数写法；空 = 供应商的默认写法
    param_style: str = ""
    price: Price = field(default_factory=Price)
    egress: str = "direct"
    first_content_timeout_s: int | None = None
    default_adopt: bool = False
    limit: MarketLimit = field(default_factory=MarketLimit)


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

    # ── 查 ─────────────────────────────────────────────────────────────

    async def models(self, *, statuses: Sequence[str] | None = None) -> list[GwMarketModel]:
        stmt = select(GwMarketModel).order_by(GwMarketModel.created_at)
        if statuses:
            stmt = stmt.where(GwMarketModel.status.in_(list(statuses)))
        return list(await self.session.scalars(stmt))

    async def model(self, uuid: UUID) -> GwMarketModel:
        row = await self.session.scalar(select(GwMarketModel).where(GwMarketModel.uuid == uuid))
        if row is None:
            raise NotFound("市场里没有这个模型")
        return row

    async def adoptions(self) -> list[GwMarketAdoption]:
        """当前租户的添加记录（在租户上下文里调）。"""
        return list(
            await self.session.scalars(
                select(GwMarketAdoption).order_by(GwMarketAdoption.created_at)
            )
        )

    async def views(self) -> list[MarketView]:
        """当前租户添加的市场模型（投影）。"""
        adoptions = await self.adoptions()
        if not adoptions:
            return []
        ids = [a.market_model_uuid for a in adoptions]
        models = {
            m.uuid: m
            for m in await self.session.scalars(
                select(GwMarketModel).where(GwMarketModel.uuid.in_(ids))
            )
        }
        return [
            MarketView(models[a.market_model_uuid], a)
            for a in adoptions
            if a.market_model_uuid in models
        ]

    async def adopters(self, model_uuid: UUID) -> list[GwMarketAdoption]:
        """添加了这个市场模型的全部企业（运营接口用，跨租户）。"""
        with TenantScope.system(SystemReason.OPS):
            return list(
                await self.session.scalars(
                    select(GwMarketAdoption).where(GwMarketAdoption.market_model_uuid == model_uuid)
                )
            )

    # ── 企业侧（在租户上下文里）─────────────────────────────────────────

    async def adopt(
        self,
        model_uuid: UUID,
        *,
        visibility: str = "public",
        source: str = "TENANT",
        actor: str,
    ) -> GwMarketAdoption:
        model = await self.model(model_uuid)
        if model.status != "listed":
            raise Conflict(
                f"{model.display_name or model.name} {STATUS_TEXT[model.status]}，不能添加"
            )
        if visibility not in ("public", "private"):
            raise Invalid("谁能选只能是全员可选或授权后可选")
        found = await self.session.scalar(
            select(GwMarketAdoption).where(GwMarketAdoption.market_model_uuid == model_uuid)
        )
        if found is not None:
            raise Conflict("本企业已经添加过这个模型了")
        if await self.session.scalar(select(GwModel.id).where(GwModel.name == model.name)):
            raise Conflict(f"本企业已经有叫 {model.name} 的模型了：先把自己那个改掉或删掉")
        (row,) = await self._add([model], visibility=visibility, source=source, actor=actor)
        if visibility == "private" and self.perms is not None:
            await self.perms.register(model.name, model.display_name or model.name, actor)
        return row

    async def _add(
        self, models: Sequence[GwMarketModel], *, visibility: str, source: str, actor: str
    ) -> list[GwMarketAdoption]:
        """登记本企业添加了这几个，一次写完。能不能加由调用方先判断。"""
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
        self.session.add_all(rows)
        await self.session.flush()
        for m in models:
            audit.record(
                self.session,
                actor=actor,
                action="market.adopt",
                target=f"model:{m.name}",
                source=source,
            )
            self._changed_in_tenant(m.name)
        return rows

    async def adoption(self, uuid: UUID) -> tuple[GwMarketAdoption, GwMarketModel]:
        row = await self.session.scalar(
            select(GwMarketAdoption).where(GwMarketAdoption.uuid == uuid)
        )
        if row is None:
            raise NotFound("本企业没有添加这个模型")
        model = await self.model(row.market_model_uuid)
        return row, model

    async def update_adoption(
        self,
        uuid: UUID,
        *,
        visibility: str | None = None,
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
        audit.record(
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
        """移除（企业自己）或撤回（运营人员）：各 Key 里它不再生效；想用再从市场添加。"""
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
        audit.record(self.session, actor=actor, action=action, target=f"model:{model.name}")
        self._changed_in_tenant(model.name)

    async def adopt_defaults(self, *, source: str, actor: str) -> list[GwMarketModel]:
        """添加全部上架中、且「开通时默认添加」的市场模型（已经添加过、和本企业模型重名的跳过）。"""
        done = {a.market_model_uuid for a in await self.adoptions()}
        own = set(await self.session.scalars(select(GwModel.name)))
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
        """本企业的配置变了；勾选了这个模型的 Key 重算有效模型（下一步由调用方做）。"""
        notify.mark(self.session, tenant_changed=True)
        self.session.info.setdefault("market_keys", set()).add(name)

    # ── 运营侧（平台范围）──────────────────────────────────────────────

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
        self.session.add(row)
        await self.session.flush()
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
        # ★ 改了上游（常见的是换密钥）：解除网关标的异常（密钥失效、余额不足）。不解除的话，
        #   企业侧一直 no_route「暂时用不了」，平台侧探测却是正常的（12-15 qwen4 换 Key 时遇到）。
        #   配置还是不对的话，下一次调用会再标上
        await self._clear_issue(row)
        return row

    async def set_status(
        self, uuid: UUID, status: str, *, reason: str = "", actor: str
    ) -> GwMarketModel:
        row = await self.model(uuid)
        if status not in STATUS_TEXT:
            raise Invalid("状态只能是上架中、已下架、已停用")
        row.status = status
        row.delist_reason = (reason.strip()[:200] or None) if status == "delisted" else None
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
        """提供给已有企业：逐个进入企业添加（全员可选）；已经添加过、名字撞了的跳过。→ 加了几个。"""
        model = await self.model(uuid)
        if model.status != "listed":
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

    async def tenant_views(self, tenant: UUID) -> list[MarketView]:
        with TenantScope.enter(tenant):
            return await self.views()

    async def set_limit(
        self, tenant: UUID, adoption: UUID, limit: MarketLimit, *, actor: str
    ) -> MarketView:
        _check_limit(limit)
        with TenantScope.enter(tenant):
            row, model = await self.adoption(adoption)
            row.rpm_override, row.concurrency_override = limit.rpm, limit.concurrency
            audit.record(
                self.session,
                actor=actor,
                action="market.limit",
                target=f"model:{model.name}",
                rpm=limit.rpm,
                concurrency=limit.concurrency,
            )
            notify.mark(self.session, tenant=tenant, tenant_changed=True)
            # 在这个企业的上下文里写下去：审计是这个企业的数据
            await self.session.flush()
            return MarketView(model, row)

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
        if result.ok:  # 同企业账号的 record_check：测通了就解除异常
            await self._clear_issue(row)
        return result

    async def _clear_issue(self, row: GwMarketModel) -> None:
        """市场模型的上游在网关里按「账号」记异常，键是市场模型的 id（market_account）。"""
        if self.accounts is not None:
            await self.accounts.health.clear(row.uuid)

    async def probe_draft(self, data: MarketInput, client: Any) -> Any:
        """保存前测试连接：用表单里的上游。"""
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

    # ── 小步骤 ─────────────────────────────────────────────────────────

    def _validate(self, data: MarketInput, *, creating: bool) -> dict[str, str]:
        """上游的校验和账号一样：供应商认识、地址格式对、不是内网地址、密钥（要的话）给了。"""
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
        # 市场模型只有一条上游：定制参数不按账号区分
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
        """市场模型改了：递增所有添加了它的企业的配置版本（网关重新加载这些企业）。"""
        for a in await self.adopters(row.uuid):
            notify.mark(self.session, tenant=a.tenant_uuid, tenant_changed=True)


def _platform_log(actor: str, action: str, target: str, **detail: Any) -> None:
    """市场模型是平台级的，不属于任何租户：不进各租户的操作日志（运营中心那边有运营审计），只记日志。"""
    logger.info("模型市场：%s %s（%s）%s", action, target, actor, detail or "")


def _check_limit(limit: MarketLimit) -> None:
    for v in (limit.rpm, limit.concurrency):
        if v is not None and v < 1:
            raise Invalid("上限至少是 1（不限就留空）")


async def keys_to_refresh(session: AsyncSession) -> list[GwApiKey]:
    """这次请求里添加、停用、移除过的市场模型：本企业勾选了它们的 Key（调用方接着重算有效模型）。"""
    names = session.info.pop("market_keys", set())
    if not names:
        return []
    out: list[GwApiKey] = []
    for key in await session.scalars(select(GwApiKey)):
        if set(key.models or []) & names:
            out.append(key)
    return out


# ───────────────────────────── 初始化项「默认模型」


class DefaultModelsItem(SetupItem):
    """新企业开通时添加模型市场里标了「开通时默认添加」的模型（全员可选）。"""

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
            await notify.flush(session)
        if not added:
            # 已经全部添加过也算：初始化记录里会记下这一项（重做时回「做过」）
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
    """测试、命令行用：删掉一个市场模型的全部添加记录（跨租户）。"""
    with TenantScope.system(SystemReason.OPS):
        await session.execute(
            delete(GwMarketAdoption).where(GwMarketAdoption.market_model_uuid == model_uuid)
        )
