"""管理接口的返回形状（kms-ui 用）。时间一律 ISO 8601（UTC）。"""

from __future__ import annotations

from typing import Any, TypedDict
from uuid import UUID

from atlas_base import iso
from atlas_ucclient import LevelName

from ..access import AdminPrincipal, Operation
from ..audit import AuditEvent, Outcome
from ..audit.models import AuditCategory
from ..audit.usage import UsageCounts, UsageStats, usage_counts
from ..keys import Key, KeyStatus, RotationPolicy, VersionState


class KeySummaryPendingDestroy(TypedDict):
    version: int
    destroy_after: str


class KeySummaryOut(TypedDict):
    id: str
    code: str
    purpose: str
    status: KeyStatus
    created_at: str
    created_by: str | None
    primary_version: int
    primary_created_at: str
    next_rotation: str
    live_versions: int
    pending_destroy: list[KeySummaryPendingDestroy]
    callers: dict[str, list[Operation]]
    last24h: UsageCounts
    #: 我对这把密钥的有效级别
    level: LevelName


def key_summary(
    key: Key,
    *,
    p: AdminPrincipal,
    policy: RotationPolicy,
    callers: dict[str, list[Operation]],
    last24h: UsageCounts,
    created_by: str | None,
) -> KeySummaryOut:
    primary = key.primary()
    return {
        "id": str(key.key_uuid),
        "code": key.code,
        "purpose": key.purpose,
        "status": KeyStatus(key.status),
        "created_at": iso(key.created_at),
        "created_by": created_by,
        "primary_version": primary.version,
        "primary_created_at": iso(primary.created_at),
        "next_rotation": iso(policy.next_at(primary.created_at)),
        "live_versions": sum(1 for v in key.versions if v.vstate is not VersionState.DESTROYED),
        "pending_destroy": [
            {"version": v.version, "destroy_after": iso(v.destroy_after)}
            for v in key.versions
            if v.vstate is VersionState.PENDING_DESTROY and v.destroy_after is not None
        ],
        "callers": callers,
        "last24h": last24h,
        "level": p.level(key.key_uuid).code,
    }


class KeyDetailVersion(TypedDict):
    version: int
    state: VersionState
    created_at: str
    state_changed_at: str | None
    destroy_after: str | None
    destroyed_at: str | None
    last_read: str | None
    denied_since_disabled: int


class KeyDetailCallerStat(TypedDict):
    caller: str
    ops: list[Operation]
    last_call: str | None
    last24h: UsageCounts


class KeyDetailDeniedCaller(TypedDict):
    caller: str
    count: int
    last: str | None
    #: 最近一次想做什么
    action: str | None


class KeyDetailOut(KeySummaryOut):
    rotation_days: int
    versions: list[KeyDetailVersion]
    caller_stats: list[KeyDetailCallerStat]
    denied_callers: list[KeyDetailDeniedCaller]


def key_detail(
    key: Key,
    *,
    summary: KeySummaryOut,
    usage: UsageStats,
    rotation_days: int,
) -> KeyDetailOut:
    callers = summary["callers"]
    return {
        **summary,
        "rotation_days": rotation_days,
        "versions": [
            {
                "version": v.version,
                "state": v.vstate,
                "created_at": iso(v.created_at),
                "state_changed_at": iso(v.state_changed_at),
                "destroy_after": iso(v.destroy_after),
                "destroyed_at": iso(v.destroyed_at),
                "last_read": iso(usage.last_read.get(v.version)),
                # 停用（待销毁）以来被拒几次：被拒过就说明还有人在用
                "denied_since_disabled": usage.denied_since.get(v.version, 0),
            }
            for v in key.versions
        ],
        "caller_stats": [
            {
                "caller": c,
                "ops": ops,
                "last_call": iso(usage.last_call.get(c)),
                "last24h": usage_counts(usage.by_caller.get(c, {})),
            }
            for c, ops in callers.items()
        ],
        # 近 24 小时不在调用方里、来调被拒的（例如评测脚本）：页签顶部一条红色横幅
        "denied_callers": [
            {
                "caller": c,
                "count": s["not_granted"],
                "last": iso(s["last"]),
                "action": s["denied_action"],
            }
            for c, s in usage.denied_callers(callers)
        ],
    }


class AuditEventOut(TypedDict):
    id: str
    at: str
    category: AuditCategory
    action: str
    key_id: str | None
    key_code: str | None
    version: int | None
    caller: str | None
    actor_id: str | None
    actor_name: str | None
    tenant_id: str | None
    params: dict[str, Any] | None
    outcome: Outcome
    reason: str | None
    request_id: str | None
    instance: str | None


def audit_view(e: AuditEvent) -> AuditEventOut:
    return {
        "id": str(e.event_uuid),
        "at": iso(e.created_at),
        "category": e.category,
        "action": e.action,
        "key_id": str(e.key_uuid) if e.key_uuid else None,
        "key_code": e.key_code,
        "version": e.version,
        "caller": e.caller_code,
        "actor_id": str(e.actor_uid) if e.actor_uid else None,
        "actor_name": e.actor_name,
        "tenant_id": str(e.tenant_uuid) if e.tenant_uuid else None,
        "params": e.params,
        "outcome": Outcome(e.outcome),
        "reason": e.reason,
        "request_id": e.request_id,
        "instance": e.instance,
    }


class AdminOut(TypedDict):
    id: str
    name: str
    account: str
    tenant_id: str
    #: 「全部密钥」的级别
    key_all: LevelName
    #: 授给单把密钥的级别：密钥 → 级别
    key_levels: dict[str, LevelName]
    can_audit: bool


def me_view(p: AdminPrincipal) -> AdminOut:
    return {
        "id": str(p.uid),
        "name": p.name,
        "account": p.account,
        "tenant_id": str(p.tenant_uuid),
        "key_all": p.key_all.code,
        "key_levels": {str(k): v.code for k, v in p.key_levels.items()},
        "can_audit": p.can_audit,
    }


def parse_uuid(raw: str | None) -> UUID | None:
    try:
        return UUID(raw) if raw else None
    except ValueError:
        return None
