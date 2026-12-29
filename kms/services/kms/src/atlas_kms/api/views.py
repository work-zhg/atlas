from __future__ import annotations

from typing import TypedDict

from atlas_base import iso

from ..access import Operation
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


def key_summary(
    key: Key,
    *,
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
    action: str | None


class KeyDetailOut(KeySummaryOut):
    rotation_days: int
    destroy_days: tuple[int, int]
    versions: list[KeyDetailVersion]
    caller_stats: list[KeyDetailCallerStat]
    denied_callers: list[KeyDetailDeniedCaller]


def key_detail(
    key: Key,
    *,
    summary: KeySummaryOut,
    usage: UsageStats,
    rotation_days: int,
    destroy_days: tuple[int, int],
) -> KeyDetailOut:
    callers = summary["callers"]
    return {
        **summary,
        "rotation_days": rotation_days,
        "destroy_days": destroy_days,
        "versions": [
            {
                "version": v.version,
                "state": v.vstate,
                "created_at": iso(v.created_at),
                "state_changed_at": iso(v.state_changed_at),
                "destroy_after": iso(v.destroy_after),
                "destroyed_at": iso(v.destroyed_at),
                "last_read": iso(usage.last_read.get(v.version)),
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
