"""库里的行 → 接口的响应体。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from ..accounts import AccountStatus
from ..db.models import GwAccount, GwApiKey, GwModel, GwModelCall, GwParamStyle, GwRoute
from ..keys import mask
from ..provider import ProviderCatalog, ProviderSpec
from ..shared.health import RouteHealth
from ..shared.kernel import Interface, ModelCaps, Price, ThinkingSupport
from ..shared.params import GENERIC_KEYS, ParamSpec, ValueType
from .schemas import (
    AccountOut,
    CallOut,
    CapsIO,
    GenericKeyOut,
    GrantOut,
    InternalModelOut,
    IssueOut,
    KeyCapsOut,
    KeyModelOut,
    KeyOut,
    MarketAdoptionInfo,
    ModelOut,
    ParamOut,
    ParamSpecIO,
    PriceIO,
    ProviderOut,
    RouteOut,
    StyleOut,
)

__all__ = [
    "account_out",
    "call_out",
    "caps_from_io",
    "caps_io",
    "generic_keys_out",
    "grant_out",
    "internal_model_out",
    "key_out",
    "market_model_out",
    "model_out",
    "params_out",
    "provider_out",
    "style_out",
]


def provider_out(spec: ProviderSpec) -> ProviderOut:
    return ProviderOut(
        code=spec.name,
        name=spec.display_name,
        formats=[f.value for f in spec.formats],
        endpoints={f.value: spec.endpoints.get(f, "") for f in spec.formats},
        can_balance=bool(spec.balance_url),
        can_list_models=spec.list_models,
        key_optional=spec.key_optional,
        needs_endpoint=spec.needs_endpoint,
        overseas=spec.overseas,
        hint=spec.model_hint,
        param_style=spec.param_style,
    )


def account_out(
    row: GwAccount, status: AccountStatus, routes: int, catalog: ProviderCatalog
) -> AccountOut:
    issue = (
        IssueOut(
            kind=status.issue.issue.value,
            since=datetime.fromtimestamp(status.issue.since),
            message=status.issue.message,
        )
        if status.issue
        else None
    )
    return AccountOut(
        id=row.uuid,
        name=row.name,
        provider=row.provider,
        provider_name=catalog.spec(row.provider).display_name,
        endpoints=dict(row.endpoints or {}),
        secret_masked=f"…{row.secret_tail}" if row.secret_tail else None,
        egress=row.egress,
        first_content_timeout_s=row.first_content_timeout_s,
        balance_alert=row.balance_alert,
        balance=row.balance,
        balance_at=row.balance_at,
        remark=row.remark,
        enabled=row.enabled,
        status=status.state,
        issue=issue,
        cooling_routes=status.cooling,
        low_balance=status.low_balance,
        routes=routes,
        checked_at=row.checked_at,
        check_error=row.check_error,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def caps_io(caps: ModelCaps) -> CapsIO:
    return CapsIO(
        interfaces=sorted(i.value for i in caps.interfaces),  # type: ignore[misc]
        vision=caps.vision,
        tools=caps.tools,
        thinking=caps.thinking.value,  # type: ignore[arg-type]
        context_window=caps.context_window,
        max_output=caps.max_output,
        params=[ParamSpecIO(**p.to_json()) for p in caps.params],
        history_thinking=caps.history_thinking,
        off_max_effort=caps.off_max_effort,  # type: ignore[arg-type]
    )


def caps_from_io(body: CapsIO) -> ModelCaps:
    """接口的能力 → ModelCaps（参数按 ParamSpec.from_json 读：通用参数的类型跟着通用参数走）。"""
    return ModelCaps(
        interfaces=frozenset(Interface(i) for i in body.interfaces),
        vision=body.vision,
        tools=body.tools,
        thinking=ThinkingSupport(body.thinking),
        context_window=body.context_window,
        max_output=body.max_output,
        params=tuple(ParamSpec.from_json(p.model_dump()) for p in body.params),
        history_thinking=body.history_thinking,
        off_max_effort=body.off_max_effort,
    )


def params_out(caps: ModelCaps) -> list[ParamOut]:
    return [ParamOut(**p.describe()) for p in caps.params]


def generic_keys_out() -> list[GenericKeyOut]:
    return [
        GenericKeyOut(
            key=g.key,
            type=g.type.value,
            label=g.label,
            description=g.description,
            choices=list(g.choices) if g.type is ValueType.ENUM else None,
            choice_labels=dict(g.choice_labels) or None,
            minimum=g.minimum,
            maximum=g.maximum,
            placeholder_only=g.placeholder_only,
        )
        for g in GENERIC_KEYS.values()
    ]


def style_out(row: GwParamStyle) -> StyleOut:
    return StyleOut(
        code=row.code,
        name=row.name,
        description=row.description,
        base=row.base,
        templates=dict(row.templates or {}),
        builtin=row.builtin,
        updated_at=row.updated_at,
    )


def _price_io(price: Price) -> PriceIO:
    return PriceIO(
        input=price.input,
        cache_hit=price.cache_hit,
        output=price.output,
        cache_write=price.cache_write,
    )


async def route_states(
    routes: Sequence[GwRoute], accounts: Mapping[UUID, GwAccount], health: RouteHealth
) -> dict[UUID, str]:
    """各线路此刻的状态：disabled（账号停用或已删）/ abnormal（账号异常）/ cooling / ok。"""
    cooling, issues = await health.lookup(
        [r.uuid for r in routes], list({r.account_uuid for r in routes})
    )
    now = datetime.now(UTC).timestamp()
    out: dict[UUID, str] = {}
    for r in routes:
        account = accounts.get(r.account_uuid)
        if account is None or not account.enabled:
            out[r.uuid] = "disabled"
        elif r.account_uuid in issues:
            out[r.uuid] = "abnormal"
        elif cooling.get(r.uuid, 0) > now:
            out[r.uuid] = "cooling"
        else:
            out[r.uuid] = "ok"
    return out


async def market_states(market_uuids: Sequence[UUID], health: RouteHealth) -> dict[UUID, str]:
    """市场模型只有一条线路，网关按市场模型的 uuid 记冷却和异常（gateway/config.py）。"""
    ids = list(market_uuids)
    cooling, issues = await health.lookup(ids, ids)
    now = datetime.now(UTC).timestamp()
    return {
        i: "abnormal" if i in issues else "cooling" if cooling.get(i, 0) > now else "ok"
        for i in ids
    }


def model_status(enabled: bool, states: Sequence[str]) -> str:
    """states 按线路优先级排好。没有一条线路是 ok 就是不可用，首选不是 ok 是走备用。"""
    if not enabled:
        return "disabled"
    if not states or all(s != "ok" for s in states):
        return "unavailable"
    if states[0] != "ok":
        return "degraded"
    return "available"


def model_out(
    row: GwModel,
    routes: list[GwRoute],
    accounts: Mapping[UUID, GwAccount],
    route_status: Mapping[UUID, str],
    *,
    admin: bool,
    access: str | None = None,
    grants: list[GrantOut] | None = None,
    keys: int = 0,
) -> ModelOut:
    ordered = sorted(routes, key=lambda r: (r.priority, r.created_at))
    states = [route_status.get(r.uuid, "ok") for r in ordered]
    status = model_status(row.enabled, states)
    return ModelOut(
        id=row.uuid,
        name=row.name,
        display_name=row.display_name or row.name,
        visibility=row.visibility,
        description=row.description,
        caps=caps_io(ModelCaps.from_json(row.caps)),
        price=_price_io(Price.from_json(row.price)),
        enabled=row.enabled,
        status=status,
        routes=[
            RouteOut(
                id=r.uuid,
                account_id=r.account_uuid,
                account_name=accounts[r.account_uuid].name
                if r.account_uuid in accounts
                else "（已删除）",
                provider=accounts[r.account_uuid].provider if r.account_uuid in accounts else "",
                upstream_model=r.upstream_model,
                priority=r.priority,
                weight=r.weight,
                param_style=r.param_style,
                status=s,
            )
            for r, s in zip(ordered, states, strict=True)
        ]
        if admin
        else [],
        access=access,
        grants=grants,
        keys=keys,
    )


def market_model_out(
    view: Any,
    *,
    access: str | None = None,
    grants: list[GrantOut] | None = None,
    keys: int = 0,
) -> ModelOut:
    """从模型市场添加的模型（market.Adoption），和本企业登记的模型放在同一张表里。没有线路：
    上游在平台，企业看不到。"""
    limit = view.limit()
    return ModelOut(
        id=view.uuid,
        name=view.name,
        display_name=view.display_name,
        visibility=view.visibility,
        description=view.description,
        caps=caps_io(ModelCaps.from_json(view.caps)),
        price=_price_io(Price.from_json(view.price)),
        enabled=view.enabled,
        status="available" if view.enabled else "disabled",
        routes=[],
        access=access,
        grants=grants,
        keys=keys,
        source="market",
        market=MarketAdoptionInfo(
            adoption_id=view.adoption.uuid,
            market_status=view.market.status,
            delist_reason=view.market.delist_reason,
            adoption_enabled=view.adoption.enabled,
            adoption_source=view.adoption.source,
            rpm=limit.rpm,
            concurrency=limit.concurrency,
        ),
    )


def grant_out(raw: dict[str, Any]) -> GrantOut:
    """用户中心的一条 ACL → 授权行。"""
    subject = raw.get("subject") or {}
    return GrantOut(
        id=str(raw.get("id") or raw.get("acl_id") or ""),
        subject_type=str(raw.get("subject_type") or subject.get("type") or "").lower(),
        subject_id=str(raw.get("subject_id") or subject.get("id") or ""),
        subject_name=str(raw.get("subject_name") or subject.get("name") or ""),
        include_sub=bool(raw.get("include_sub")),
        permission=str(raw.get("permission") or raw.get("level") or ""),
    )


def key_out(
    key: GwApiKey,
    models: Mapping[str, GwModel],
    *,
    spent: Decimal = Decimal(0),
    last_used: datetime | None = None,
) -> KeyOut:
    effective = set(key.effective_models or [])

    def state(name: str) -> str:
        row = models.get(name)
        if row is None:
            return "missing"
        if name not in effective:
            return "revoked"
        return "ok" if row.enabled else "disabled"

    return KeyOut(
        id=key.uuid,
        key_type=key.key_type,
        label=key.label,
        name=key.name,
        user_id=key.user_uuid,
        client_type=key.client_type,
        client_code=key.client_code,
        models=[
            KeyModelOut(
                name=m, display_name=models[m].display_name if m in models else m, state=state(m)
            )
            for m in key.models or []
        ],
        status=key.status,
        block_reason=key.block_reason,
        masked=mask(key.secret_tail),
        monthly_budget=key.monthly_budget,
        rpm=key.rpm,
        expires_at=key.expires_at,
        caps=KeyCapsOut(
            monthly_budget=key.cap_monthly_budget,
            rpm=key.cap_rpm,
            expires_at=key.cap_expires_at,
        )
        if key.key_type == "user"
        else None,
        spent_this_month=spent,
        last_used_at=last_used,
        created_at=key.created_at,
        rotated_at=key.rotated_at,
    )


def internal_model_out(row: Any, provider: str = "", status: str = "available") -> InternalModelOut:
    """row：本企业登记的模型（GwModel），或从模型市场添加的（market.Adoption）。"""
    caps = ModelCaps.from_json(row.caps)
    return InternalModelOut(
        name=row.name,
        display_name=row.display_name or row.name,
        interfaces=sorted(i.value for i in caps.interfaces),
        params=params_out(caps),
        provider=provider,
        max_input_tokens=caps.context_window,
        max_output_tokens=caps.max_output,
        supports_vision=caps.vision,
        capabilities=caps_io(caps),
        visibility=row.visibility,
        source=getattr(row, "origin", "own"),
        status=status,
    )


def call_out(row: GwModelCall) -> CallOut:
    return CallOut(
        id=row.call_uuid,
        started_at=row.started_at,
        model=row.model,
        key_id=row.key_uuid,
        key_kind=row.key_kind,
        session=row.session_key,
        entry_format=row.entry_format,
        status=row.status,
        error_category=row.error_category,
        attempts=list(row.attempts or []),
        first_content_ms=row.first_content_ms,
        duration_ms=row.duration_ms,
        input_tokens=row.input_tokens,
        cache_write_tokens=row.cache_write_tokens,
        cache_hit_tokens=row.cache_hit_tokens,
        output_tokens=row.output_tokens,
        estimated=row.estimated,
        cost=row.cost,
        notes=dict(row.notes or {}),
    )
