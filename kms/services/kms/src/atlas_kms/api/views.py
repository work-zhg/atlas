"""管理接口的返回形状（kms-ui 用）。时间一律 ISO 8601（UTC）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from ..access import AdminPrincipal, Operation
from ..audit import AuditEvent
from ..keys import Key, RotationPolicy, VersionState


def iso(t: datetime | None) -> str | None:
    return t.isoformat() if t else None


def ops_view(ops: list[Operation]) -> list[str]:
    return [o.value for o in ops]


def key_summary(
    key: Key,
    *,
    p: AdminPrincipal,
    policy: RotationPolicy,
    callers: dict[str, list[Operation]],
    last24h: dict[str, int],
    created_by: str | None,
) -> dict[str, Any]:
    primary = key.primary()
    return {
        "id": str(key.key_uuid),
        "code": key.code,
        "purpose": key.purpose,
        "status": key.status,
        "created_at": iso(key.created_at),
        "created_by": created_by,
        "primary_version": primary.version,
        "primary_created_at": iso(primary.created_at),
        "next_rotation": iso(policy.next_at(primary.created_at)),
        "live_versions": sum(1 for v in key.versions if v.vstate is not VersionState.DESTROYED),
        "pending_destroy": [
            {"version": v.version, "destroy_after": iso(v.destroy_after)}
            for v in key.versions
            if v.vstate is VersionState.PENDING_DESTROY
        ],
        "callers": {c: ops_view(o) for c, o in callers.items()},
        "last24h": last24h,
        "level": p.level(key.key_uuid).name,
    }


def key_detail(
    key: Key,
    *,
    summary: dict[str, Any],
    last_read: dict[int, datetime],
    denied_since: dict[int, int],
    last_call: dict[str, datetime],
    by_caller: dict[str, dict[str, Any]],
    rotation_days: int,
) -> dict[str, Any]:
    callers: dict[str, list[str]] = summary["callers"]
    return {
        **summary,
        "rotation_days": rotation_days,
        "versions": [
            {
                "version": v.version,
                "state": v.state,
                "created_at": iso(v.created_at),
                "state_changed_at": iso(v.state_changed_at),
                "destroy_after": iso(v.destroy_after),
                "destroyed_at": iso(v.destroyed_at),
                "last_read": iso(last_read.get(v.version)),
                # 停用（待销毁）以来被拒几次：被拒过就说明还有人在用
                "denied_since_disabled": denied_since.get(v.version, 0),
            }
            for v in key.versions
        ],
        "caller_stats": [
            {
                "caller": c,
                "ops": ops,
                "last_call": iso(last_call.get(c)),
                "last24h": {
                    k: by_caller.get(c, {}).get(k, 0)
                    for k in ("encrypt", "decrypt", "rewrap", "data_key", "denied", "failed")
                },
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
            for c, s in sorted(by_caller.items())
            if s["not_granted"] and c not in callers
        ],
    }


def audit_view(e: AuditEvent) -> dict[str, Any]:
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
        "outcome": e.outcome,
        "reason": e.reason,
        "request_id": e.request_id,
        "instance": e.instance,
    }


def me_view(p: AdminPrincipal) -> dict[str, Any]:
    return {
        "id": str(p.uid),
        "name": p.name,
        "account": p.account,
        "tenant_id": str(p.tenant_uuid),
        "key_all": p.key_all.name,
        "key_levels": {str(k): v.name for k, v in p.key_levels.items()},
        "can_audit": p.can_audit,
    }


def parse_uuid(raw: str | None) -> UUID | None:
    try:
        return UUID(raw) if raw else None
    except ValueError:
        return None
