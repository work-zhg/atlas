"""模型和线路：模型是对外的名字，线路决定背后走哪个账号的哪个上游模型。

    模型名      调用时传的 model，租户内唯一、不能改；Key、授权、用量都按它记
    能力        对调用方的承诺：支持的接口（对话 / 向量 / 重排）、登记的参数（shared/params.py）、
                看图、工具、上下文、最大输出。管理员登记，没登记的一律按不支持
    价格        对内统一价（元 / 百万 token），不管走哪条线路都按它算；空 = 不计费
    线路        至少一条；同一账号的同一上游模型不能出现两次；每条线路选一种参数写法
                （不选按账号供应商的默认）。线路做不做得到登记的能力由管理员负责
    公有 / 私有  公有的谁都能选；私有的授权给人或部门后才能选（授权在用户中心：数据编码 Model，
                数据标识 = 模型名）

★ 改完按租户递增配置版本号（ConfigNotifier）；公有改私有、删除、停用会影响 Key 的有效模型，由调用方
  （接口层）接着重算受影响的 Key。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditLog
from .db.models import GwAccount, GwModel, GwRoute, Visibility
from .errors import Conflict, Invalid, NotFound
from .notify import ConfigNotifier
from .perms import Grant, Permissions
from .provider import PROVIDERS
from .shared.kernel import ModelCaps, Price
from .shared.params import EFFORT_LEVELS, spec_problems
from .styles import StyleService

__all__ = ["MODEL_NAME_PATTERN", "ModelInput", "ModelRegistry", "RouteInput", "check_caps"]

logger = logging.getLogger(__name__)

MODEL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


@dataclass(frozen=True)
class RouteInput:
    account_uuid: UUID
    upstream_model: str = ""
    priority: int = 1
    weight: int = 1
    #: 参数写法（gw_param_style.code）；空 = 账号供应商的默认写法
    param_style: str = ""


@dataclass(frozen=True)
class ModelInput:
    display_name: str
    visibility: Visibility = "private"
    description: str = ""
    #: None = 新建时只登记对话接口、不登记参数；修改时不改
    caps: ModelCaps | None = None
    price: Price = field(default_factory=Price)
    enabled: bool = True
    routes: Sequence[RouteInput] = ()


class ModelRegistry:
    def __init__(self, session: AsyncSession, perms: Permissions) -> None:
        self.session = session
        self.perms = perms

    # ── 查 ─────────────────────────────────────────────────────────────

    async def rows(self) -> list[GwModel]:
        return list(await self.session.scalars(select(GwModel).order_by(GwModel.name)))

    async def get(self, uuid: UUID) -> GwModel:
        row = await self.session.scalar(select(GwModel).where(GwModel.uuid == uuid))
        if row is None:
            raise NotFound("模型不存在")
        return row

    async def by_name(self, name: str) -> GwModel | None:
        return await self.session.scalar(select(GwModel).where(GwModel.name == name))

    async def by_names(self) -> dict[str, GwModel]:
        return {m.name: m for m in await self.rows()}

    async def catalog(self) -> dict[str, Any]:
        """本企业能用的全部模型：自己登记的（GwModel）加上从模型市场添加的（market.Adoption）。

        两种对外的样子一样（名字、类型、可见范围、启用、能力、价格）：Key 能选什么、有效模型、
        内部目录都按它判断。名字全平台唯一，不会撞。"""
        from .market import MarketService

        out: dict[str, Any] = dict(await self.by_names())
        for view in await MarketService(self.session).views():
            out.setdefault(view.name, view)
        return out

    async def routes(self, model_uuids: Sequence[UUID] | None = None) -> dict[UUID, list[GwRoute]]:
        stmt = select(GwRoute).order_by(GwRoute.priority, GwRoute.created_at)
        if model_uuids is not None:
            stmt = stmt.where(GwRoute.model_uuid.in_(list(model_uuids)))
        out: dict[UUID, list[GwRoute]] = {}
        for r in await self.session.scalars(stmt):
            out.setdefault(r.model_uuid, []).append(r)
        return out

    async def accounts(self) -> dict[UUID, GwAccount]:
        return {a.uuid: a for a in await self.session.scalars(select(GwAccount))}

    # ── 改 ─────────────────────────────────────────────────────────────

    async def create(
        self, name: str, data: ModelInput, *, grants: Sequence[Grant] = (), actor: str
    ) -> GwModel:
        name = name.strip()
        if not MODEL_NAME_PATTERN.match(name):
            raise Invalid("模型名只能用字母、数字和 . _ : / -，以字母或数字开头，最长 128 个字符")
        if await self.by_name(name) is not None:
            raise Conflict(f"已经有叫 {name} 的模型了")
        from .market import MarketNames

        await MarketNames(self.session).check_tenant_name(name)
        self._check_basics(data)
        accounts = await self.accounts()
        caps = data.caps or ModelCaps()
        check_caps(caps, accounts={str(r.account_uuid) for r in data.routes})
        row = GwModel(
            name=name,
            display_name=(data.display_name or name)[:100],
            visibility=data.visibility,
            description=data.description,
            caps=caps.to_json(),
            price=data.price.to_json(),
            enabled=data.enabled,
            created_by=actor,
            updated_by=actor,
        )
        self.session.add(row)
        await self.session.flush()
        await self._set_routes(row, data.routes, accounts)
        # 用户中心里登记成一条数据（登记人成为所有者）；私有模型顺带授权
        await self.perms.register(row.name, row.display_name, actor)
        if grants:
            await self.perms.grant(row.name, actor, list(grants))
        AuditLog.record(
            self.session, actor=actor, action="model.create", target=f"model:{row.name}"
        )
        ConfigNotifier.mark(self.session, tenant=row.tenant_uuid, tenant_changed=True)
        return row

    async def update(self, row: GwModel, data: ModelInput, *, actor: str) -> bool:
        """→ 公有 / 私有、启用状态有没有变（变了要重算 Key 的有效模型）。"""
        self._check_basics(data)
        accounts = await self.accounts()
        caps = data.caps or ModelCaps.from_json(row.caps)
        check_caps(caps, accounts={str(r.account_uuid) for r in data.routes})
        affects_keys = row.visibility != data.visibility or row.enabled != data.enabled
        renamed = row.display_name != (data.display_name or row.name)
        row.display_name = (data.display_name or row.name)[:100]
        row.visibility = data.visibility
        row.description = data.description
        row.caps = caps.to_json()
        row.price = data.price.to_json()
        row.enabled = data.enabled
        row.updated_by = actor
        await self._set_routes(row, data.routes, accounts)
        if renamed:
            await self.perms.rename(row.name, row.display_name)
        AuditLog.record(
            self.session, actor=actor, action="model.update", target=f"model:{row.name}"
        )
        ConfigNotifier.mark(self.session, tenant=row.tenant_uuid, tenant_changed=True)
        return affects_keys

    async def set_enabled(self, row: GwModel, enabled: bool, *, actor: str) -> None:
        row.enabled = enabled
        row.updated_by = actor
        AuditLog.record(
            self.session,
            actor=actor,
            action="model.enable" if enabled else "model.disable",
            target=f"model:{row.name}",
        )
        ConfigNotifier.mark(self.session, tenant=row.tenant_uuid, tenant_changed=True)

    async def delete(self, row: GwModel, *, actor: str) -> None:
        tenant_uuid = row.tenant_uuid
        await self.session.execute(delete(GwRoute).where(GwRoute.model_uuid == row.uuid))
        AuditLog.record(
            self.session, actor=actor, action="model.delete", target=f"model:{row.name}"
        )
        await self.session.delete(row)
        await self.session.flush()
        await self.perms.remove(row.name)
        ConfigNotifier.mark(self.session, tenant=tenant_uuid, tenant_changed=True)

    # ── 线路 ───────────────────────────────────────────────────────────

    async def _set_routes(
        self, row: GwModel, routes: Sequence[RouteInput], accounts: dict[UUID, GwAccount]
    ) -> None:
        if not routes:
            raise Invalid("至少要有一条线路")
        seen: set[tuple[UUID, str]] = set()
        styles = await StyleService(self.session).codes()
        planned: list[tuple[RouteInput, str, str]] = []
        for r in routes:
            account = accounts.get(r.account_uuid)
            if account is None:
                raise Invalid("线路里的账号不存在")
            upstream = (r.upstream_model or row.name).strip()
            if (r.account_uuid, upstream) in seen:
                raise Invalid(f"同一账号「{account.name}」的同一上游模型 {upstream} 出现了两次")
            seen.add((r.account_uuid, upstream))
            if r.weight < 1 or r.priority < 0:
                raise Invalid("权重至少是 1，优先级不能是负数")
            style = r.param_style.strip() or default_style(account.provider)
            if style not in styles:
                raise Invalid(f"线路「{account.name} · {upstream}」的参数写法 {style} 不存在")
            planned.append((r, upstream, style))
        await self.session.execute(delete(GwRoute).where(GwRoute.model_uuid == row.uuid))
        for r, upstream, style in planned:
            self.session.add(
                GwRoute(
                    model_uuid=row.uuid,
                    account_uuid=r.account_uuid,
                    upstream_model=upstream[:200],
                    priority=r.priority,
                    weight=r.weight,
                    param_style=style,
                )
            )
        await self.session.flush()

    @staticmethod
    def _check_basics(data: ModelInput) -> None:
        if data.visibility not in ("public", "private"):
            raise Invalid("可见范围只能是公有或私有")
        prices = [data.price.input, data.price.cache_hit, data.price.output]
        if data.price.cache_write is not None:
            prices.append(data.price.cache_write)
        if any(p < 0 for p in prices):
            raise Invalid("价格不能是负数")


def default_style(provider: str) -> str:
    """加线路时没选写法：用账号供应商的默认写法（provider/spec.py 的 param_style）。"""
    spec = PROVIDERS.get(provider)
    return spec.param_style if spec is not None else "standard"


def check_caps(caps: ModelCaps, *, accounts: set[str] | None = None) -> None:
    """登记的能力对不对：至少一个接口；参数按 spec_problems；定制参数只能用于这个模型
    线路上的账号。"""
    problems: list[str] = []
    if not caps.interfaces:
        problems.append("至少勾一个支持的接口")
    problems.extend(spec_problems(caps.params))
    if caps.off_max_effort is not None and caps.off_max_effort not in EFFORT_LEVELS:
        problems.append(f"关闭思考时的力度上限只能是 {'、'.join(EFFORT_LEVELS)}")
    if accounts is not None:
        for p in caps.params:
            stray = [a for a in p.accounts if a not in accounts]
            if stray:
                problems.append(f"定制参数 {p.key} 选了这个模型线路上没有的账号")
    if problems:
        raise Invalid("；".join(problems))
