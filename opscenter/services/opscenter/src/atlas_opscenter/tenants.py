from __future__ import annotations

import logging
import os
import socket
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, TypedDict
from uuid import UUID, uuid4

from atlas_base import heard, iso, localize, said, utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_opsapi import OperatorStamp
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import TENANT_MODULE
from .audit import AuditLog, Who, who_shown
from .db.models import (
    Initiator,
    OperationKind,
    OperationStatus,
    OperationStep,
    StepAction,
    StepStatus,
    TenantOperation,
)
from .errors import Conflict, Invalid, NotFound, OpsError, Upstream
from .gateway import CallFailed, Capability, OpsClient, SystemRegistry, stamp_of
from .gateway_api import (
    AdminInfo,
    OpsGateway,
    TenantAdminPassword,
    TenantCounts,
    TenantCreated,
    TenantInfo,
    UserCenterOpsApi,
)
from .i18n import t
from .operation_repository import OperationRepository
from .setup import Quota, Selection, SetupCatalog, parse_selection

__all__ = [
    "Initiator",
    "OpenRequest",
    "OperationSweeper",
    "StepRunner",
    "TenantOps",
    "operation_view",
]

logger = logging.getLogger(__name__)

_RETRY = (timedelta(seconds=10), timedelta(minutes=10))
_REJECT = (timedelta(minutes=5), timedelta(hours=1))
_MAX_STEPS_PER_ADVANCE = 50
RUNNING_MAX = 100
_CONFIRM_AFTER = timedelta(minutes=3)


def backoff(attempts: int, *, rejected: bool) -> timedelta:
    first, cap = _REJECT if rejected else _RETRY
    return min(first * 2 ** min(max(attempts - 1, 0), 10), cap)


@dataclass
class OpenRequest:
    code: str
    name: str
    admin: dict[str, Any]
    max_users: int | None = None
    expires_at: datetime | None = None
    blocked_apps: list[str] = field(default_factory=list)
    params: dict[str, dict[str, Any]] = field(default_factory=dict)
    quotas: dict[str, Quota] = field(default_factory=dict)
    setup: Selection = field(default_factory=dict)
    initiator: Initiator = Initiator.OPERATOR
    admin_password: str | None = field(default=None, repr=False)


class _Voided(Exception):
    pass


class OperationPlanner:
    def __init__(self, registry: SystemRegistry) -> None:
        self.registry = registry

    def plan(self, kind: OperationKind, params: dict[str, Any]) -> list[tuple[str, StepAction]]:
        uc = self.registry.user_center.code
        life = [e.code for e in self.registry.with_capability(Capability.LIFECYCLE)]
        order = self.registry.order
        if kind == "OPEN":
            return [
                (uc, StepAction.CREATE_TENANT),
                *[(s, StepAction.CREATE) for s in order.for_create(life)],
            ]
        if kind == "SUSPEND":
            return [(uc, StepAction.BLOCK)]
        if kind == "RESUME":
            return [(uc, StepAction.UNBLOCK)]
        if kind == "CLOSE":
            return [
                *[(s, StepAction.DELETE) for s in order.for_delete(life)],
                (uc, StepAction.DELETE_TENANT),
            ]
        if kind == "BACKFILL":
            return [(params["system"], StepAction.CREATE)]
        chosen = [s for s in life if s in (params.get("setup") or {})]
        return [(s, StepAction.CREATE) for s in order.for_create(chosen)]


class StepOut(TypedDict):
    id: str
    seq: int
    system: str
    action: StepAction
    status: StepStatus
    attempts: int
    next_attempt_at: str
    last_error: str | None
    rejected: bool
    result: dict[str, Any] | None
    finished_at: str | None


class OperationOut(TypedDict):
    id: str
    tenant_id: str
    tenant_code: str
    kind: OperationKind
    status: OperationStatus
    initiator: Initiator
    reason: str | None
    requested_by: str | None
    created_at: str
    finished_at: str | None
    stuck: bool
    steps: list[StepOut]


def operation_view(op: TenantOperation, steps: list[OperationStep]) -> OperationOut:
    return {
        "id": str(op.operation_uuid),
        "tenant_id": str(op.tenant_uuid),
        "tenant_code": op.tenant_code,
        "kind": op.kind,
        "status": op.status,
        "initiator": Initiator(op.initiator),
        "reason": op.reason,
        "requested_by": who_shown(op.requested_by_name, op.requested_by),
        "created_at": op.created_at.isoformat(),
        "finished_at": iso(op.finished_at),
        "stuck": any(s.status == StepStatus.FAILED for s in steps),
        "steps": [
            {
                "id": str(s.step_uuid),
                "seq": s.seq,
                "system": s.system,
                "action": StepAction(s.action),
                "status": StepStatus(s.status),
                "attempts": s.attempts,
                "next_attempt_at": s.next_attempt_at.isoformat(),
                "last_error": s.problem,
                "rejected": s.rejected,
                "result": s.result,
                "finished_at": iso(s.finished_at),
            }
            for s in steps
        ],
    }


class StepRunner:
    def __init__(self, client: OpsClient) -> None:
        self.client = client

    async def advance(
        self, session: AsyncSession, op: TenantOperation, still_mine: Callable[[], Awaitable[bool]]
    ) -> bool:
        repo = OperationRepository(session)
        steps = (await repo.steps_of([op.operation_uuid]))[op.operation_uuid]
        for _ in range(_MAX_STEPS_PER_ADVANCE):
            step = next((s for s in steps if s.status != StepStatus.DONE), None)
            if step is None:
                await self._finish(session, op)
                return True
            now = utcnow()
            if step.next_attempt_at > now:
                return False
            try:
                done, result = await self._execute(op, step, steps)
            except _Voided as exc:
                await self._void(session, op, step, said(exc))
                return True
            except CallFailed as exc:
                step.status = StepStatus.FAILED
                step.attempts += 1
                step.rejected = not exc.retryable
                step.problem = exc.message
                step.next_attempt_at = now + backoff(step.attempts, rejected=step.rejected)
                await session.commit()
                logger.warning(
                    "租户 %s 的 %s：%s/%s 失败（第 %d 次）：%s",
                    op.tenant_code,
                    op.kind,
                    step.system,
                    step.action,
                    step.attempts,
                    exc.message,
                )
                return False
            step.result = _merge(step.result, result)
            step.problem, step.rejected = None, False
            if done:
                step.status = StepStatus.DONE
                step.finished_at = now
            else:
                step.status = StepStatus.PENDING
                step.attempts += 1
                step.next_attempt_at = now
            await session.commit()
            if not await still_mine():
                logger.warning("租户 %s 的 %s 已经由别的实例接手", op.tenant_code, op.kind)
                return False
        return False

    async def _finish(self, session: AsyncSession, op: TenantOperation) -> None:
        op.finish()
        if op.audit_uuid is not None:
            await AuditLog.complete(session, op.audit_uuid, "OK")
        await session.commit()
        logger.info("租户 %s 的 %s 做完了", op.tenant_code, op.kind)

    async def _void(
        self, session: AsyncSession, op: TenantOperation, step: OperationStep, why: str
    ) -> None:
        step.status = StepStatus.FAILED
        step.attempts += 1
        step.rejected = True
        step.problem = why
        op.void()
        if op.audit_uuid is not None:
            await AuditLog.complete(session, op.audit_uuid, "FAILED")
        await session.commit()
        logger.info("租户 %s 的 %s 作废：%s", op.tenant_code, op.kind, why)

    async def _execute(
        self, op: TenantOperation, step: OperationStep, steps: list[OperationStep]
    ) -> tuple[bool, dict[str, Any] | None]:
        stamp = stamp_of(
            op.requested_by,
            op.requested_by_name,
            operation=op.operation_uuid,
            idempotency_key=step.step_uuid,
        )
        tenant = op.tenant_uuid
        gateway = OpsGateway(self.client)
        params = op.params or {}
        match StepAction(step.action):
            case StepAction.CREATE_TENANT:
                try:
                    opened = await gateway.user_center(stamp).create_tenant(params["create"])
                except CallFailed as exc:
                    if exc.code == "TENANT_CODE_EXISTS":
                        raise _Voided(t("operation.codeTaken")) from exc
                    raise
                return True, _admin_result(opened)
            case StepAction.CONFIRM_TENANT:
                try:
                    got = await gateway.user_center(stamp).tenant(tenant)
                except CallFailed as exc:
                    if exc.status == 404:
                        raise _Voided(t("operation.neverCreated")) from exc
                    raise
                return True, {"confirmed": True, "admin_uuid": got["admin_id"]}
            case StepAction.CREATE:
                body = {
                    "params": (params.get("params") or {}).get(step.system) or {},
                    "setup": (params.get("setup") or {}).get(step.system) or {},
                    "basics": await self._basics(op, steps, stamp),
                }
                out = await gateway.lifecycle(step.system, stamp).create(tenant, body)
                return True, {"setup": [_outcome(o) for o in out.get("setup") or []]}
            case StepAction.BLOCK | StepAction.UNBLOCK:
                blocked = step.action == StepAction.BLOCK
                await gateway.user_center(stamp).set_blocked(tenant, blocked)
                return True, None
            case StepAction.DELETE | StepAction.PURGE:
                out = await gateway.lifecycle(step.system, stamp).delete(tenant)
                return not out.get("remaining", False), {"deleted": out.get("deleted") or {}}
            case StepAction.SET_QUOTA:
                quota = (params.get("quotas") or {}).get(step.system) or {}
                await gateway.lifecycle(step.system, stamp).create(tenant, {"params": quota})
                return True, None
            case StepAction.INSTALL_SKILLS:
                await gateway.lifecycle(step.system, stamp).create(tenant, {})
                return True, None
            case StepAction.SUSPEND | StepAction.RESUME:
                return True, {"skipped": t("operation.skipped")}
            case StepAction.DELETE_TENANT:
                out = await gateway.user_center(stamp).delete_tenant(tenant)
                return True, {"deleted": out.get("deleted") or {}}

    async def _basics(
        self, op: TenantOperation, steps: list[OperationStep], stamp: OperatorStamp
    ) -> dict[str, Any]:
        params = op.params or {}
        if params.get("basics"):
            return dict(params["basics"])
        first = next(
            (
                s
                for s in steps
                if s.action in (StepAction.CREATE_TENANT, StepAction.CONFIRM_TENANT) and s.result
            ),
            None,
        )
        if first is not None and (first.result or {}).get("admin_uuid"):
            r = first.result or {}
            return {"admin_uuid": r["admin_uuid"], "admin_account": r.get("admin_account")}
        got = await OpsGateway(self.client).user_center(stamp).tenant(op.tenant_uuid)
        return {"admin_uuid": got["admin_id"]}


def _outcome(answer: Mapping[str, Any]) -> dict[str, Any]:
    return {"item": answer["item"], "status": answer["status"], "note": heard(answer, "note")}


def _admin_result(out: TenantCreated) -> dict[str, Any]:
    admin = out["admin"]
    return {"admin_account": admin["account"], "admin_uuid": admin["id"]}


def _merge(old: dict[str, Any] | None, new: dict[str, Any] | None) -> dict[str, Any] | None:
    if not new:
        return old
    out = dict(old or {})
    for k, v in new.items():
        if k == "deleted" and isinstance(v, dict):
            acc = dict(out.get("deleted") or {})
            for name, n in v.items():
                acc[name] = acc.get(name, 0) + int(n or 0)
            out["deleted"] = acc
        else:
            out[k] = v
    return out


class OperationBrief(TypedDict):
    """进行中的操作；stuck：有一步失败了、等着重试。"""

    id: str
    kind: OperationKind
    stuck: bool
    done: int
    total: int


class TenantDetailOut(TenantInfo):
    source: Initiator | None


class TenantRow(TenantDetailOut):
    operation: OperationBrief | None


class TenantPageOut(TypedDict):
    data: list[TenantRow]
    total: int
    counts: TenantCounts


class TenantOpenedOut(TypedDict):
    operation: OperationOut
    tenant: TenantInfo | None
    admin: AdminInfo | None
    temp_password: str | None
    message: str | None


class BackfillOut(TypedDict):
    started: int
    skipped: list[str]


class TenantOps:
    def __init__(self, session: AsyncSession, client: OpsClient) -> None:
        self.session = session
        self.repo = OperationRepository(session)
        self.client = client
        self.registry = client.registry
        self.planner = OperationPlanner(client.registry)

    def _directory(self, who: Who) -> UserCenterOpsApi:
        return OpsGateway(self.client).user_center(stamp_of(who.operator_uuid, who.name))

    @staticmethod
    async def _ask[T](asked: Awaitable[T]) -> T:
        try:
            return await asked
        except CallFailed as exc:
            if exc.status == 404:
                raise NotFound("TENANT_NOT_FOUND", t("tenant.notFound")) from exc
            if exc.retryable:
                raise Upstream("UPSTREAM_UNAVAILABLE", exc.message) from exc
            raise OpsError("UPSTREAM_REJECTED", exc.message) from exc

    async def search(self, who: Who, **params: Any) -> TenantPageOut:
        page = await self._ask(self._directory(who).search(params))
        uuids = [UUID(t["id"]) for t in page["data"]]
        sources = await self._sources(uuids)
        briefs = await self._briefs(uuids)
        return {
            "data": [
                {**t, "source": sources.get(u), "operation": briefs.get(u)}
                for u, t in zip(uuids, page["data"], strict=True)
            ],
            "total": page["total"],
            "counts": page["counts"],
        }

    async def get(self, tenant_uuid: UUID, who: Who) -> TenantInfo:
        return await self._ask(self._directory(who).tenant(tenant_uuid))

    async def detail(self, tenant_uuid: UUID, who: Who) -> TenantDetailOut:
        t = await self.get(tenant_uuid, who)
        return {**t, "source": (await self._sources([tenant_uuid])).get(tenant_uuid)}

    async def code_taken(self, code: str, who: Who) -> bool:
        return await self._ask(self._directory(who).code_taken(code))

    async def _sources(self, tenant_uuids: Sequence[UUID]) -> dict[UUID, Initiator]:
        return await self.repo.openers(tenant_uuids)

    async def operations(self, tenant_uuid: UUID) -> list[OperationOut]:
        ops = await self.repo.of_tenant(tenant_uuid)
        steps = await self.repo.steps_of([op.operation_uuid for op in ops])
        return [operation_view(op, steps[op.operation_uuid]) for op in ops]

    async def running(self) -> list[OperationOut]:
        ops = await self._running()
        steps = await self.repo.steps_of([op.operation_uuid for op in ops])
        return [operation_view(op, steps[op.operation_uuid]) for op in ops]

    async def _running(
        self, tenant_uuids: Sequence[UUID] | None = None, *, limit: int = RUNNING_MAX
    ) -> list[TenantOperation]:
        return await self.repo.running(tenant_uuids, limit=limit)

    async def _briefs(self, tenant_uuids: Sequence[UUID]) -> dict[UUID, OperationBrief]:
        ops = await self._running(tenant_uuids)
        if not ops:
            return {}
        progress = await self.repo.progress([o.operation_uuid for o in ops])
        return {
            o.tenant_uuid: {
                "id": str(o.operation_uuid),
                "kind": o.kind,
                "stuck": progress[o.operation_uuid].stuck,
                "done": progress[o.operation_uuid].done,
                "total": progress[o.operation_uuid].total,
            }
            for o in ops
        }

    async def open(self, req: OpenRequest, by: Who) -> TenantOpenedOut:
        tenant_uuid = uuid4()
        code = (req.code or "").strip().lower()
        create = {
            "uuid": str(tenant_uuid),
            "code": code,
            "name": req.name,
            "admin": req.admin,
            "max_users": req.max_users,
            "expires_at": req.expires_at.isoformat() if req.expires_at else None,
            "blocked_apps": req.blocked_apps,
        }
        setup = await SetupCatalog(self.client).check(req.setup, complete=True)
        params = {"create": create, "params": self._create_params(req), "setup": setup}
        op, steps = await self._start(
            tenant_uuid, code, "OPEN", by, params, None, initiator=req.initiator
        )
        first = steps[0]
        stamp = stamp_of(
            by.operator_uuid, by.name, operation=op.operation_uuid, idempotency_key=first.step_uuid
        )
        payload = create
        if req.admin_password is not None:
            payload = {**create, "admin": {**req.admin, "password": req.admin_password}}
        try:
            out = await OpsGateway(self.client).user_center(stamp).create_tenant(payload)
        except CallFailed as exc:
            if not exc.retryable:
                raise OpsError(
                    "TENANT_REJECTED",
                    exc.message,
                    upstream_code=exc.code,
                    reason=exc.reason,
                    field=exc.details.get("field"),
                ) from exc
            first.status = StepStatus.FAILED
            first.attempts = 1
            first.problem = exc.message
            if req.admin_password is not None:
                first.action = StepAction.CONFIRM_TENANT
                first.next_attempt_at = utcnow() + _CONFIRM_AFTER
                message = t("open.confirming")
            else:
                first.next_attempt_at = utcnow() + backoff(1, rejected=False)
                message = t("open.willContinue")
            return {
                "operation": operation_view(op, steps),
                "tenant": None,
                "admin": None,
                "temp_password": None,
                "message": message,
            }
        first.status = StepStatus.DONE
        first.attempts = 1
        first.finished_at = utcnow()
        first.result = _admin_result(out)
        if len(steps) == 1:
            op.finish()
            entry_uuid = op.audit_uuid
            if entry_uuid is not None:
                await self.session.flush()
                await AuditLog.complete(self.session, entry_uuid, "OK")
        return {
            "operation": operation_view(op, steps),
            "tenant": out["tenant"],
            "admin": out["admin"],
            "temp_password": out["temp_password"],
            "message": None,
        }

    def _create_params(self, req: OpenRequest) -> dict[str, dict[str, Any]]:
        out = {code: dict(p) for code, p in req.params.items()}
        for code in out:
            entry = self.registry.get(code)
            if entry is None or not entry.has(Capability.LIFECYCLE):
                raise Invalid(
                    "VALIDATION_FAILED", t("tenant.noDataNeededFor", code=code), field="params"
                )
        for code, quota in req.quotas.items():
            entry = self.registry.get(code)
            if entry is None or not entry.has(Capability.CAPACITY):
                raise Invalid(
                    "VALIDATION_FAILED", t("quota.notSupported", code=code), field="quotas"
                )
            out.setdefault(code, {}).update(quota)
        return out

    async def setup(self, tenant_uuid: UUID, raw: Any, by: Who) -> OperationOut:
        info = await self.get(tenant_uuid, by)
        if info["is_system"]:
            raise Conflict("SYSTEM_TENANT", t("tenant.platformNoSetup"))
        selection = await SetupCatalog(self.client).check(parse_selection(raw), complete=False)
        selection = {k: v for k, v in selection.items() if any(v.values())}
        if not selection:
            raise Invalid("VALIDATION_FAILED", t("setup.chooseOne"), field="setup")
        params = {"setup": selection, "basics": {"admin_uuid": info["admin_id"]}}
        op, steps = await self._start(tenant_uuid, info["code"], "SETUP", by, params, None)
        return operation_view(op, steps)

    async def suspend(self, tenant_uuid: UUID, reason: str | None, by: Who) -> OperationOut:
        info = await self.get(tenant_uuid, by)
        _guard_system(info, t("tenant.platformNoSuspend"))
        op, steps = await self._start(
            tenant_uuid, info["code"], "SUSPEND", by, {}, reason or localize(t("tenant.suspended"))
        )
        return operation_view(op, steps)

    async def resume(self, tenant_uuid: UUID, by: Who) -> OperationOut:
        info = await self.get(tenant_uuid, by)
        if info["status"] == "active" and not await self._was_suspended(tenant_uuid):
            raise Conflict("TENANT_ACTIVE", t("tenant.notSuspended"))
        op, steps = await self._start(tenant_uuid, info["code"], "RESUME", by, {}, None)
        return operation_view(op, steps)

    async def close(self, tenant_uuid: UUID, confirm_code: str, by: Who) -> OperationOut:
        info = await self.get(tenant_uuid, by)
        _guard_system(info, t("tenant.platformNoClose"))
        if info["status"] != "suspended":
            raise Conflict("TENANT_NOT_SUSPENDED", t("tenant.suspendFirst"))
        if (confirm_code or "").strip().lower() != info["code"]:
            raise Invalid("CONFIRM_MISMATCH", t("tenant.codeMismatch"), field="confirm_code")
        op, steps = await self._start(tenant_uuid, info["code"], "CLOSE", by, {}, None)
        return operation_view(op, steps)

    async def backfill(self, system: str, by: Who) -> BackfillOut:
        entry = self.registry.get(system)
        if entry is None or not entry.has(Capability.LIFECYCLE):
            raise Invalid(
                "VALIDATION_FAILED", t("tenant.noDataNeeded", system=system), field="system"
            )
        tenants = await self._ask(self._directory(by).tenants())
        wanted = {UUID(t["id"]): t["code"] for t in tenants if t["status"] != "closed"}
        started = await self._start_many(wanted, "BACKFILL", by, {"system": system}, None)
        return {
            "started": len(started),
            "skipped": [code for tenant, code in wanted.items() if tenant not in started],
        }

    async def _was_suspended(self, tenant_uuid: UUID) -> bool:
        last = await self.repo.of_tenant(tenant_uuid, limit=1)
        return bool(last) and last[0].kind == "SUSPEND"

    async def _start(
        self,
        tenant_uuid: UUID,
        code: str,
        kind: OperationKind,
        by: Who,
        params: dict[str, Any],
        reason: str | None,
        *,
        initiator: Initiator = Initiator.OPERATOR,
    ) -> tuple[TenantOperation, list[OperationStep]]:
        started = await self._start_many(
            {tenant_uuid: code}, kind, by, params, reason, initiator=initiator
        )
        if tenant_uuid not in started:
            raise _running()
        return started[tenant_uuid]

    async def _start_many(
        self,
        tenants: Mapping[UUID, str],
        kind: OperationKind,
        by: Who,
        params: dict[str, Any],
        reason: str | None,
        *,
        initiator: Initiator = Initiator.OPERATOR,
    ) -> dict[UUID, tuple[TenantOperation, list[OperationStep]]]:
        busy = await self.repo.busy(tenants)
        out = {
            tenant: self._operation(tenant, code, kind, by, params, reason, initiator)
            for tenant, code in tenants.items()
            if tenant not in busy
        }
        self.repo.add(out.values())
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if "uq_ops_tenant_operation_running" not in str(exc.orig):
                raise
            raise _running() from exc
        return out

    def _operation(
        self,
        tenant_uuid: UUID,
        code: str,
        kind: OperationKind,
        by: Who,
        params: dict[str, Any],
        reason: str | None,
        initiator: Initiator,
    ) -> tuple[TenantOperation, list[OperationStep]]:
        entry = AuditLog.record(
            self.session,
            by,
            f"tenant.{kind.lower()}",
            module=TENANT_MODULE,
            target=code,
            tenant_uuid=tenant_uuid,
            detail=_audit_detail(params, reason),
        )
        op = TenantOperation(
            operation_uuid=uuid4(),
            tenant_uuid=tenant_uuid,
            tenant_code=code,
            kind=kind,
            status="RUNNING",
            initiator=initiator,
            reason=reason,
            params=params or None,
            requested_by=by.operator_uuid,
            requested_by_name=by.name,
            audit_uuid=entry.audit_uuid,
        )
        steps = [
            OperationStep(
                step_uuid=uuid4(),
                operation_uuid=op.operation_uuid,
                seq=i,
                system=system,
                action=action,
                status=StepStatus.PENDING,
                attempts=0,
                next_attempt_at=utcnow(),
                rejected=False,
            )
            for i, (system, action) in enumerate(self.planner.plan(kind, params), start=1)
        ]
        return op, steps

    async def retry_now(self, operation_uuid: UUID, by: Who) -> OperationOut:
        op = await self.repo.get(operation_uuid)
        if op is None:
            raise NotFound("OPERATION_NOT_FOUND", t("operation.notFound"))
        steps = (await self.repo.steps_of([op.operation_uuid]))[op.operation_uuid]
        for s in steps:
            if s.status == StepStatus.FAILED:
                s.next_attempt_at = utcnow()
        AuditLog.record(
            self.session,
            by,
            "tenant.retry",
            module=TENANT_MODULE,
            target=op.tenant_code,
            tenant_uuid=op.tenant_uuid,
        )
        return operation_view(op, steps)

    async def update(self, tenant_uuid: UUID, data: dict[str, Any], by: Who) -> TenantInfo:
        out = await self._ask(self._directory(by).update_tenant(tenant_uuid, data))
        AuditLog.record(
            self.session,
            by,
            "tenant.update",
            module=TENANT_MODULE,
            target=out["code"],
            tenant_uuid=tenant_uuid,
            detail=data,
            result="OK",
        )
        return out

    async def reissue_admin_password(self, tenant_uuid: UUID, by: Who) -> TenantAdminPassword:
        if (await self._sources([tenant_uuid])).get(tenant_uuid) == Initiator.SIGNUP:
            raise Conflict("SIGNUP_TENANT", t("tenant.signupPassword"))
        out = await self._ask(self._directory(by).reissue_admin_password(tenant_uuid))
        AuditLog.record(
            self.session,
            by,
            "tenant.reissue_admin_password",
            module=TENANT_MODULE,
            target=out["admin"]["account"],
            tenant_uuid=tenant_uuid,
            result="OK",
        )
        return out


def _running() -> Conflict:
    return Conflict("OPERATION_RUNNING", t("operation.running"))


def _guard_system(info: TenantInfo, refusal: str) -> None:
    if info["is_system"]:
        raise Conflict("SYSTEM_TENANT", refusal)


def _audit_detail(params: dict[str, Any], reason: str | None) -> dict[str, Any] | None:
    detail: dict[str, Any] = {}
    if reason:
        detail["reason"] = reason
    create = params.get("create")
    if create:
        detail.update(
            {
                "name": create.get("name"),
                "admin": (create.get("admin") or {}).get("account"),
                "max_users": create.get("max_users"),
                "expires_at": create.get("expires_at"),
                "blocked_apps": create.get("blocked_apps") or None,
            }
        )
    if params.get("params"):
        detail["params"] = params["params"]
    if params.get("setup"):
        detail["setup"] = params["setup"]
    if params.get("system"):
        detail["system"] = params["system"]
    return detail or None


def _instance() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class OperationSweeper(Job):
    type = "opscenter.operation_sweep"
    description = t("job.operationSweep")

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], runner: StepRunner, lease_s: float
    ) -> None:
        self._sessions = sessions
        self._runner = runner
        self._lease = timedelta(seconds=lease_s)
        self._owner = _instance()

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await self.tick()

    async def tick(self) -> int:
        now = utcnow()
        async with self._sessions() as s:
            due = await OperationRepository(s).due(now, 20)
        done = 0
        # 逐个：每个操作各自领、各自推进（一步是一次跨系统调用），别的副本也在领
        for op_uuid in due:
            if await self._advance(op_uuid):
                done += 1
        return done

    async def _advance(self, op_uuid: UUID) -> bool:
        now = utcnow()
        async with self._sessions() as s:
            repo = OperationRepository(s)
            claimed = await repo.claim(op_uuid, self._owner, now=now, until=now + self._lease)
            await s.commit()
            if not claimed:
                return False
            op = await repo.get(op_uuid)
            assert op is not None
            try:
                return await self._runner.advance(s, op, lambda: self._extend(op_uuid))
            except Exception:
                logger.exception("推进租户操作 %s 出错", op_uuid)
                return False
            finally:
                await s.rollback()
                await self._release(op_uuid)

    async def _extend(self, op_uuid: UUID) -> bool:
        return await self._mine(op_uuid, lease_until=utcnow() + self._lease)

    async def _release(self, op_uuid: UUID) -> None:
        await self._mine(op_uuid, lease_owner=None, lease_until=None)

    async def _mine(self, op_uuid: UUID, **values: Any) -> bool:
        async with self._sessions() as s:
            changed = await OperationRepository(s).update_mine(op_uuid, self._owner, **values)
            await s.commit()
            return changed
