"""租户（c4-model/opscenter/code-tenants.html）：开通、停用、恢复、关闭、补建，拆成按系统的步骤。

    开通   用户中心建租户（含根部门、首个管理员、开通的应用）→ 各系统创建（带上开通时给它填的
          参数，如 Atlas、知识库的份额；初始化开关，如模型平台的默认模型、Atlas 的通用助手；企业
          基本信息）。「各系统」= 登记里声明了租户生命周期的，先后按登记里的依赖（order.py）
    停用   只让用户中心挡住：这个租户的人登录不了，取角色权限、数据权限一律无权限。不通知业务系统
    恢复   只让用户中心放开
    关闭   各系统删数据（分批，删完为止）→ 用户中心删租户
    补建   新登记的系统：对现有每个租户调一次它的创建（初始化项按它的默认开关做）
    补做初始化  对一个已有企业：只调选中项所在的系统、只带这几项的开关（setup.py）

★ 业务系统不知道租户状态：契约里只有创建、删除。到期不另外发起停用 —— 用户中心把到期算作挡住。

★ 一次操作记成 TenantOperation（ops_tenant_operation + ops_operation_step），后台任务推进，每做完
  一步保存一次；失败不放弃，退避后一直重试（对方明确拒绝的退避更长、界面标红），可以立即重做。
★ 开通的第一步在接口里同步跑：临时密码要当场交给运营人员，不落库、不写审计；没拿到时「补发」。
  第一步被用户中心明确拒绝（企业代码重复等）时，这次开通整个作废，什么都没留下。
★ 每一步用 step_uuid 作幂等键；开通时租户 uuid 由运营中心先生成，用户中心按它幂等建。
★ 租户本身（名单、名字、状态、到期）不在运营库里存一份，一律问用户中心。
★ 自助注册（signup.py）只是开通的另一个发起人（initiator = SIGNUP）：第一步带上注册人自己设的密码，
  只在这一次调用里，不进操作的参数、审计和日志。同步那一次没等到回答，后台手里没有密码、不能再建，
  就把这一步改成「只确认」（CONFIRM_TENANT）：建成了接着做，没建成整个操作作废（VOID）。
  自助注册的企业不补发临时密码（首个管理员的密码是他自己设的）。
"""

from __future__ import annotations

import logging
import os
import socket
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from atlas_jobs import Job, JobContext, NoParams
from atlas_opsapi import OperatorStamp
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import TENANT_MODULE
from .audit import Who, complete, record
from .db.models import OperationStep, TenantOperation
from .db.types import utcnow
from .errors import Conflict, Invalid, NotFound, OpsError, Upstream
from .gateway import CallFailed, Capability, OpsClient, SystemRegistry, stamp_of
from .setup import Selection, SetupCatalog, parse_selection

__all__ = [
    "Initiator",
    "OpenRequest",
    "OperationSweeper",
    "StepRunner",
    "TenantOps",
    "operation_view",
]

logger = logging.getLogger(__name__)

#: 退避：可以重做的从 10 秒起翻倍、最长 10 分钟；被拒绝的从 5 分钟起翻倍、最长 1 小时
_RETRY = (timedelta(seconds=10), timedelta(minutes=10))
_REJECT = (timedelta(minutes=5), timedelta(hours=1))
#: 一次推进最多连做多少步（删除一批算一步）：别让一个大租户占住实例
_MAX_STEPS_PER_ADVANCE = 50
#: 页面上最多列多少个进行中的操作（一个租户同时最多一个，平时只有几个）
RUNNING_MAX = 100
#: 自助注册建企业没等到回答时，过多久再去确认：用户中心建企业是一个事务，远比调用超时短；
#: 等它做完再问，免得它还没提交就被判成「没建成」
_CONFIRM_AFTER = timedelta(minutes=3)


class Initiator(StrEnum):
    """谁发起的操作。"""

    OPERATOR = "OPERATOR"
    #: 自助注册：没有运营人员（requested_by 为空）
    SIGNUP = "SIGNUP"


def backoff(attempts: int, *, rejected: bool) -> timedelta:
    first, cap = _REJECT if rejected else _RETRY
    # 翻 10 次早就到上限了。指数不封顶的话，失败几十次后超出 timedelta 能表示的范围会抛错，
    # 下次重试的时间写不进去，变成每轮都立刻重试
    return min(first * 2 ** min(max(attempts - 1, 0), 10), cap)


@dataclass
class OpenRequest:
    code: str
    name: str
    #: 首个管理员：账号、姓名、邮箱（自助注册时没有邮箱）
    admin: dict[str, Any]
    max_users: int | None = None
    expires_at: datetime | None = None
    #: 开通的应用编码
    apps: list[str] = field(default_factory=list)
    #: 各系统的创建参数：{系统编码: 参数}。没给的系统按它自己的默认（份额用默认份额）
    params: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: 控制台的便捷项，开通时并进 params：各系统的份额（{系统编码: 份额}）
    quotas: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: 初始化开关 {系统编码: {初始化项: 开 / 关}}；没给的项按各项的默认值（开通时补全写明）
    setup: Selection = field(default_factory=dict)
    initiator: Initiator = Initiator.OPERATOR
    #: 自助注册时注册人自己设的密码：只交给用户中心那一次（不进 admin、操作参数、审计、日志）
    admin_password: str | None = field(default=None, repr=False)


class _Voided(Exception):
    """自助注册的第一步确认用户中心没建成：整个操作作废。"""


class Planner:
    """把一种操作排成步骤（顺序规则都在这里）。"""

    def __init__(self, registry: SystemRegistry) -> None:
        self.registry = registry

    def plan(self, kind: str, params: dict[str, Any]) -> list[tuple[str, str]]:
        uc = self.registry.user_center.code
        life = [e.code for e in self.registry.with_capability(Capability.LIFECYCLE)]
        order = self.registry.order
        if kind == "OPEN":
            return [(uc, "CREATE_TENANT"), *[(s, "CREATE") for s in order.for_create(life)]]
        if kind == "SUSPEND":
            return [(uc, "BLOCK")]
        if kind == "RESUME":
            return [(uc, "UNBLOCK")]
        if kind == "CLOSE":
            return [*[(s, "DELETE") for s in order.for_delete(life)], (uc, "DELETE_TENANT")]
        if kind == "BACKFILL":
            return [(params["system"], "CREATE")]
        if kind == "SETUP":
            chosen = [s for s in life if s in (params.get("setup") or {})]
            return [(s, "CREATE") for s in order.for_create(chosen)]
        raise ValueError(kind)


def operation_view(op: TenantOperation, steps: list[OperationStep]) -> dict[str, Any]:
    return {
        "id": str(op.operation_uuid),
        "tenant_id": str(op.tenant_uuid),
        "tenant_code": op.tenant_code,
        "kind": op.kind,
        "status": op.status,
        "initiator": op.initiator,
        "reason": op.reason,
        "requested_by": op.requested_by_name,
        "created_at": op.created_at.isoformat(),
        "finished_at": op.finished_at.isoformat() if op.finished_at else None,
        "stuck": any(s.status == "FAILED" for s in steps),
        "steps": [
            {
                "id": str(s.step_uuid),
                "seq": s.seq,
                "system": s.system,
                "action": s.action,
                "status": s.status,
                "attempts": s.attempts,
                "next_attempt_at": s.next_attempt_at.isoformat(),
                "last_error": s.last_error,
                "rejected": s.rejected,
                "result": s.result,
                "finished_at": s.finished_at.isoformat() if s.finished_at else None,
            }
            for s in steps
        ],
    }


async def _steps(session: AsyncSession, op: TenantOperation) -> list[OperationStep]:
    return (await _steps_of(session, [op]))[op.operation_uuid]


async def _steps_of(
    session: AsyncSession, ops: Sequence[TenantOperation]
) -> dict[UUID, list[OperationStep]]:
    out: dict[UUID, list[OperationStep]] = {op.operation_uuid: [] for op in ops}
    if out:
        rows = await session.scalars(
            select(OperationStep)
            .where(OperationStep.operation_uuid.in_(out))
            .order_by(OperationStep.seq)
        )
        for step in rows:
            out[step.operation_uuid].append(step)
    return out


# ───────────────────────────── 推进


class StepRunner:
    """推进一个操作：取下一步，调对方的运营接口（带幂等键和运营人员），按结果记成功或失败。"""

    def __init__(self, client: OpsClient) -> None:
        self.client = client

    async def advance(
        self, session: AsyncSession, op: TenantOperation, still_mine: Callable[[], Awaitable[bool]]
    ) -> bool:
        """→ 操作做完了没有。每做完一步提交一次：崩在半路从下一步接着做。

        still_mine：每做完一步续一次租约，返回还归不归本实例。★ 关闭租户要删很多批，几十步加起来
        比一个租约长得多，不续的话别的实例会中途接手，两边一起推进。
        """
        steps = await _steps(session, op)
        for _ in range(_MAX_STEPS_PER_ADVANCE):
            step = next((s for s in steps if s.status != "DONE"), None)
            if step is None:
                await self._finish(session, op)
                return True
            now = utcnow()
            if step.next_attempt_at > now:
                return False
            try:
                done, result = await self._execute(op, step, steps)
            except _Voided as exc:
                await self._void(session, op, step, str(exc))
                return True
            except CallFailed as exc:
                step.status = "FAILED"
                step.attempts += 1
                step.rejected = not exc.retryable
                step.last_error = exc.message[:2000]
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
            step.last_error, step.rejected = None, False
            if done:
                step.status = "DONE"
                step.finished_at = now
            else:
                # 删除没删完：这一步保持未完成，马上再做一批（同一个幂等键）
                step.status = "PENDING"
                step.attempts += 1
                step.next_attempt_at = now
            await session.commit()
            if not await still_mine():
                logger.warning("租户 %s 的 %s 已经由别的实例接手", op.tenant_code, op.kind)
                return False
        return False

    async def _finish(self, session: AsyncSession, op: TenantOperation) -> None:
        op.status = "DONE"
        op.finished_at = utcnow()
        op.lease_owner = op.lease_until = None
        if op.audit_uuid is not None:
            await complete(session, op.audit_uuid, "OK")
        await session.commit()
        logger.info("租户 %s 的 %s 做完了", op.tenant_code, op.kind)

    async def _void(
        self, session: AsyncSession, op: TenantOperation, step: OperationStep, why: str
    ) -> None:
        now = utcnow()
        step.status = "FAILED"
        step.attempts += 1
        step.rejected = True
        step.last_error = why
        op.status = "VOID"
        op.finished_at = now
        op.lease_owner = op.lease_until = None
        if op.audit_uuid is not None:
            await complete(session, op.audit_uuid, "FAILED")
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
        t = op.tenant_uuid
        call = self.client.call
        params = op.params or {}
        match step.action:
            case "CREATE_TENANT":
                out = await call(step.system, "POST", "/tenants", params["create"], stamp=stamp)
                # ★ 临时密码不留：同步那一次已经交给运营人员；重做出来的不管（要的话补发）
                return True, _admin_result(out)
            case "CONFIRM_TENANT":
                # 自助注册：手里没有密码，不能再建，只问这个租户 uuid 建没建成
                try:
                    got = await call(step.system, "GET", f"/tenants/{t}", stamp=stamp)
                except CallFailed as exc:
                    if exc.status == 404:
                        raise _Voided("用户中心没有建成这个企业：这次自助注册作废") from exc
                    raise
                return True, {"confirmed": True, "admin_uuid": (got or {}).get("admin_id")}
            case "CREATE":
                body = {
                    "params": (params.get("params") or {}).get(step.system) or {},
                    "setup": (params.get("setup") or {}).get(step.system) or {},
                    "basics": await self._basics(op, steps, stamp),
                }
                out = await call(step.system, "PUT", f"/tenants/{t}", body, stamp=stamp)
                return True, {"setup": (out or {}).get("setup") or []}
            case "BLOCK" | "UNBLOCK":
                await call(step.system, "POST", f"/tenants/{t}/{step.action.lower()}", stamp=stamp)
                return True, None
            case "DELETE" | "PURGE":
                out = await call(step.system, "DELETE", f"/tenants/{t}", stamp=stamp) or {}
                return not out.get("remaining", False), {"deleted": out.get("deleted") or {}}
            # ★ 升级前排好的步骤（各系统改成只有创建、删除之前）：照新契约做完
            case "SET_QUOTA":
                quota = (params.get("quotas") or {}).get(step.system) or {}
                await call(step.system, "PUT", f"/tenants/{t}", {"params": quota}, stamp=stamp)
                return True, None
            case "INSTALL_SKILLS":
                await call(step.system, "PUT", f"/tenants/{t}", {}, stamp=stamp)
                return True, None
            case "SUSPEND" | "RESUME":
                return True, {"skipped": "业务系统不再参与停用、恢复"}
            case "DELETE_TENANT":
                out = await call(step.system, "DELETE", f"/tenants/{t}", stamp=stamp) or {}
                return True, {"deleted": out.get("deleted") or {}}
        raise ValueError(step.action)

    async def _basics(
        self, op: TenantOperation, steps: list[OperationStep], stamp: OperatorStamp
    ) -> dict[str, Any]:
        """企业基本信息：补做初始化时发起就写进了参数；开通时取用户中心那一步的结果；都没有（补建、
        自助注册只确认过的）就现问用户中心。"""
        params = op.params or {}
        if params.get("basics"):
            return dict(params["basics"])
        apps = (params.get("create") or {}).get("apps") or []
        first = next(
            (s for s in steps if s.action in ("CREATE_TENANT", "CONFIRM_TENANT") and s.result),
            None,
        )
        if first is not None and (first.result or {}).get("admin_uuid"):
            r = first.result or {}
            return {
                "admin_uuid": r["admin_uuid"],
                "admin_account": r.get("admin_account"),
                "apps": apps,
            }
        uc = self.client.registry.user_center.code
        got = await self.client.call(uc, "GET", f"/tenants/{op.tenant_uuid}", stamp=stamp) or {}
        return {"admin_uuid": got.get("admin_id"), "apps": apps}


def _admin_result(out: dict[str, Any] | None) -> dict[str, Any]:
    """用户中心建企业的结果里留下首个管理员（后面各系统做初始化要用）；不留临时密码。"""
    admin = (out or {}).get("admin") or {}
    return {"admin_account": admin.get("account"), "admin_uuid": admin.get("id")}


def _merge(old: dict[str, Any] | None, new: dict[str, Any] | None) -> dict[str, Any] | None:
    """删除是分批的：各批删了多少条累加起来。"""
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


# ───────────────────────────── 入口


class TenantOps:
    def __init__(self, session: AsyncSession, client: OpsClient) -> None:
        self.session = session
        self.client = client
        self.registry = client.registry
        self.planner = Planner(client.registry)

    @property
    def _uc(self) -> str:
        return self.registry.user_center.code

    async def _uc_call(
        self,
        method: str,
        path: str,
        payload: Any = None,
        *,
        who: Who,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """直接问用户中心（不属于某个操作的读写）。失败翻成接口错误。"""
        try:
            return await self.client.call(
                self._uc,
                method,
                path,
                payload,
                stamp=stamp_of(who.operator_uuid, who.name),
                params=params,
            )
        except CallFailed as exc:
            if exc.status == 404:
                raise NotFound("TENANT_NOT_FOUND", "租户不存在") from exc
            if exc.retryable:
                raise Upstream("UPSTREAM_UNAVAILABLE", exc.message) from exc
            raise OpsError("UPSTREAM_REJECTED", exc.message) from exc

    # ── 查

    async def search(self, who: Who, **params: Any) -> dict[str, Any]:
        """一页租户（用户中心给），补上来源和进行中的操作。→ {data, total, counts}"""
        page = await self._uc_call("GET", "/tenants/search", who=who, params=params)
        uuids = [UUID(t["id"]) for t in page["data"]]
        sources = await self._sources(uuids)
        briefs = await self._briefs(uuids)
        page["data"] = [
            {**t, "source": sources.get(u), "operation": briefs.get(u)}
            for u, t in zip(uuids, page["data"], strict=True)
        ]
        return page

    async def in_progress(self, who: Who) -> list[dict[str, Any]]:
        """有进行中操作的租户（左侧列表，页面每 10 秒问一次）。没有就不用问用户中心。"""
        briefs = await self._briefs()
        if not briefs:
            return []
        page = await self._uc_call(
            "GET",
            "/tenants/search",
            who=who,
            params={"ids": [str(u) for u in briefs], "limit": len(briefs)},
        )
        found = {UUID(t["id"]): t for t in page["data"]}
        return [{**found[u], "operation": op} for u, op in briefs.items() if u in found]

    async def get(self, tenant_uuid: UUID, who: Who) -> dict[str, Any]:
        return await self._uc_call("GET", f"/tenants/{tenant_uuid}", who=who)  # type: ignore[no-any-return]

    async def detail(self, tenant_uuid: UUID, who: Who) -> dict[str, Any]:
        t = await self.get(tenant_uuid, who)
        return {**t, "source": (await self._sources([tenant_uuid])).get(tenant_uuid)}

    async def code_taken(self, code: str, who: Who) -> bool:
        """企业代码有没有被占用：问用户中心，只回答是或否。"""
        out = await self._uc_call("GET", f"/tenant-codes/{code}", who=who)
        return bool((out or {}).get("taken"))

    async def _sources(self, tenant_uuids: Sequence[UUID]) -> dict[UUID, str]:
        """租户的来源 = 开通它的那次操作的发起人（OPERATOR | SIGNUP）。不是运营中心开的（系统租户、
        运营中心之前建的）没有。"""
        stmt = select(TenantOperation.tenant_uuid, TenantOperation.initiator).where(
            TenantOperation.kind == "OPEN",
            TenantOperation.status != "VOID",
            TenantOperation.tenant_uuid.in_(tenant_uuids),
        )
        return {t: i for t, i in (await self.session.execute(stmt)).all()}

    async def operations(self, tenant_uuid: UUID) -> list[dict[str, Any]]:
        ops = list(
            await self.session.scalars(
                select(TenantOperation)
                .where(TenantOperation.tenant_uuid == tenant_uuid)
                .order_by(TenantOperation.created_at.desc())
            )
        )
        steps = await _steps_of(self.session, ops)
        return [operation_view(op, steps[op.operation_uuid]) for op in ops]

    async def running(self) -> list[dict[str, Any]]:
        ops = await self._running()
        steps = await _steps_of(self.session, ops)
        return [operation_view(op, steps[op.operation_uuid]) for op in ops]

    async def _running(
        self, tenant_uuids: Sequence[UUID] | None = None, *, limit: int = RUNNING_MAX
    ) -> list[TenantOperation]:
        """进行中的操作（一个租户同时最多一个）。做完就不在里面；卡住很多时只给最早的一批。"""
        stmt = select(TenantOperation).where(TenantOperation.status == "RUNNING")
        if tenant_uuids is not None:
            stmt = stmt.where(TenantOperation.tenant_uuid.in_(tenant_uuids))
        stmt = stmt.order_by(TenantOperation.created_at, TenantOperation.id).limit(limit)
        return list(await self.session.scalars(stmt))

    async def _briefs(
        self, tenant_uuids: Sequence[UUID] | None = None
    ) -> dict[UUID, dict[str, Any]]:
        """→ {租户: 进行中的操作}。stuck：有一步失败了、等着重试。"""
        ops = await self._running(tenant_uuids)
        if not ops:
            return {}
        stuck = set(
            await self.session.scalars(
                select(OperationStep.operation_uuid).where(
                    OperationStep.operation_uuid.in_([o.operation_uuid for o in ops]),
                    OperationStep.status == "FAILED",
                )
            )
        )
        return {
            o.tenant_uuid: {
                "id": str(o.operation_uuid),
                "kind": o.kind,
                "stuck": o.operation_uuid in stuck,
            }
            for o in ops
        }

    # ── 开通

    async def open(self, req: OpenRequest, by: Who) -> dict[str, Any]:
        tenant_uuid = uuid4()
        create = {
            "uuid": str(tenant_uuid),
            "code": (req.code or "").strip().lower(),
            "name": req.name,
            "admin": req.admin,
            "max_users": req.max_users,
            "expires_at": req.expires_at.isoformat() if req.expires_at else None,
            "apps": req.apps,
        }
        # ★ 每一项都写明（没勾过的取默认值）存进操作参数：重试用的是发起那一刻的选择
        setup = await SetupCatalog(self.client).check(req.setup, complete=True)
        params = {"create": create, "params": self._create_params(req), "setup": setup}
        op, steps = await self._start(
            tenant_uuid, create["code"], "OPEN", by, params, None, initiator=req.initiator
        )
        first = steps[0]
        stamp = stamp_of(
            by.operator_uuid, by.name, operation=op.operation_uuid, idempotency_key=first.step_uuid
        )
        # ★ 注册人的密码只在这一次调用里：不进操作的参数（params）、审计和日志
        payload = create
        if req.admin_password is not None:
            payload = {**create, "admin": {**req.admin, "password": req.admin_password}}
        try:
            out = await self.client.call(self._uc, "POST", "/tenants", payload, stamp=stamp)
        except CallFailed as exc:
            if not exc.retryable:
                # 用户中心明确拒绝（企业代码重复、格式不对……）：这次开通作废，什么都没留下
                raise OpsError(
                    "TENANT_REJECTED",
                    exc.message,
                    upstream_code=exc.code,
                    reason=exc.reason,
                    field=exc.details.get("field"),
                ) from exc
            first.status = "FAILED"
            first.attempts = 1
            first.last_error = exc.message[:2000]
            if req.admin_password is not None:
                # 没等到回答：后台手里没有密码，不能再建 —— 过一会儿只确认建没建成
                first.action = "CONFIRM_TENANT"
                first.next_attempt_at = utcnow() + _CONFIRM_AFTER
                message = "正在确认企业有没有建好"
            else:
                first.next_attempt_at = utcnow() + backoff(1, rejected=False)
                message = (
                    "用户中心暂时连不上，后台会接着建；建好后用「补发临时密码」拿首个管理员的密码"
                )
            return {
                "operation": operation_view(op, steps),
                "tenant": None,
                "admin": None,
                "temp_password": None,
                "message": message,
            }
        first.status = "DONE"
        first.attempts = 1
        first.finished_at = utcnow()
        first.result = _admin_result(out)
        if len(steps) == 1:
            # 只有建租户这一步（没有登记存租户数据的系统）：这次开通就做完了
            op.status, op.finished_at = "DONE", utcnow()
            entry_uuid = op.audit_uuid
            if entry_uuid is not None:
                await self.session.flush()
                await complete(self.session, entry_uuid, "OK")
        return {
            "operation": operation_view(op, steps),
            "tenant": out["tenant"],
            "admin": out["admin"],
            # ★ 只在这次响应里出现：不落库、不写审计
            "temp_password": out["temp_password"],
            "message": None,
        }

    def _create_params(self, req: OpenRequest) -> dict[str, dict[str, Any]]:
        """各系统的创建参数：显式给的 params，并上控制台的份额。默认数据（默认技能、默认模型……）
        不在这里：是初始化开关（req.setup）。"""
        out = {code: dict(p) for code, p in req.params.items()}
        for code in out:
            entry = self.registry.get(code)
            if entry is None or not entry.has(Capability.LIFECYCLE):
                raise Invalid("VALIDATION_FAILED", f"系统 {code} 不接租户", field="params")
        for code, quota in req.quotas.items():
            entry = self.registry.get(code)
            if entry is None or not entry.has(Capability.CAPACITY):
                raise Invalid("VALIDATION_FAILED", f"系统 {code} 没有份额", field="quotas")
            out.setdefault(code, {}).update(quota)
        return out

    # ── 补做初始化

    async def setup(self, tenant_uuid: UUID, raw: Any, by: Who) -> dict[str, Any]:
        """对一个已有企业补做初始化：只调选中项所在的系统、只带这几项的开关；各系统按自己的初始化
        记录只做没做过的。企业基本信息现问用户中心（没有建企业那一步的结果可取）。"""
        t = await self.get(tenant_uuid, by)
        if t.get("is_system"):
            raise Conflict("SYSTEM_TENANT", "系统租户不做初始化：它不经开通")
        selection = await SetupCatalog(self.client).check(parse_selection(raw), complete=False)
        selection = {k: v for k, v in selection.items() if any(v.values())}
        if not selection:
            raise Invalid("VALIDATION_FAILED", "至少选一项要补做的初始化", field="setup")
        params = {
            "setup": selection,
            "basics": {"admin_uuid": t.get("admin_id"), "apps": []},
        }
        op, steps = await self._start(tenant_uuid, t["code"], "SETUP", by, params, None)
        return operation_view(op, steps)

    # ── 停用、恢复、关闭

    async def suspend(self, tenant_uuid: UUID, reason: str | None, by: Who) -> dict[str, Any]:
        t = await self.get(tenant_uuid, by)
        _guard_system(t, "停用")
        op, steps = await self._start(tenant_uuid, t["code"], "SUSPEND", by, {}, reason or "停用")
        return operation_view(op, steps)

    async def resume(self, tenant_uuid: UUID, by: Who) -> dict[str, Any]:
        t = await self.get(tenant_uuid, by)
        if t["status"] == "active" and not await self._was_suspended(tenant_uuid):
            raise Conflict("TENANT_ACTIVE", "这个租户没有停用")
        op, steps = await self._start(tenant_uuid, t["code"], "RESUME", by, {}, None)
        return operation_view(op, steps)

    async def close(self, tenant_uuid: UUID, confirm_code: str, by: Who) -> dict[str, Any]:
        t = await self.get(tenant_uuid, by)
        _guard_system(t, "关闭")
        if t["status"] != "suspended":
            raise Conflict("TENANT_NOT_SUSPENDED", "只能关闭已停用的租户：先停用")
        if (confirm_code or "").strip().lower() != t["code"]:
            raise Invalid("CONFIRM_MISMATCH", "企业代码输得不对", field="confirm_code")
        op, steps = await self._start(tenant_uuid, t["code"], "CLOSE", by, {}, None)
        return operation_view(op, steps)

    # ── 补建

    async def backfill(self, system: str, by: Who) -> dict[str, Any]:
        """新登记的系统：对用户中心里现有的每个租户发起一个只有「这个系统创建」一步的操作。

        创建能重做，补多了也没事。还有进行中操作的租户跳过（之后再补一次就行）。
        """
        entry = self.registry.get(system)
        if entry is None or not entry.has(Capability.LIFECYCLE):
            raise Invalid("VALIDATION_FAILED", f"系统 {system} 不接租户", field="system")
        tenants = await self._uc_call("GET", "/tenants", who=by) or []
        wanted = {UUID(t["id"]): t["code"] for t in tenants if t.get("status") != "closed"}
        started = await self._start_many(wanted, "BACKFILL", by, {"system": system}, None)
        return {
            "started": len(started),
            "skipped": [code for tenant, code in wanted.items() if tenant not in started],
        }

    async def _was_suspended(self, tenant_uuid: UUID) -> bool:
        """用户中心那边已经放开了，但上一次停用可能做了一半：看最后一次操作是不是停用。"""
        last = await self.session.scalar(
            select(TenantOperation)
            .where(TenantOperation.tenant_uuid == tenant_uuid)
            .order_by(TenantOperation.created_at.desc())
            .limit(1)
        )
        return last is not None and last.kind == "SUSPEND"

    async def _start(
        self,
        tenant_uuid: UUID,
        code: str,
        kind: str,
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
        kind: str,
        by: Who,
        params: dict[str, Any],
        reason: str | None,
        *,
        initiator: Initiator = Initiator.OPERATOR,
    ) -> dict[UUID, tuple[TenantOperation, list[OperationStep]]]:
        """给几个租户（uuid → 企业代码）各发起一个同样的操作，一次写完。

        还有进行中操作的不在返回里。写的这一刻别处正好也发起了（唯一约束）：整批不写，抛冲突。
        """
        busy = set(
            await self.session.scalars(
                select(TenantOperation.tenant_uuid).where(
                    TenantOperation.tenant_uuid.in_(tenants), TenantOperation.status == "RUNNING"
                )
            )
        )
        out = {
            tenant: self._operation(tenant, code, kind, by, params, reason, initiator)
            for tenant, code in tenants.items()
            if tenant not in busy
        }
        self.session.add_all(op for op, _ in out.values())
        self.session.add_all(step for _, steps in out.values() for step in steps)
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
        kind: str,
        by: Who,
        params: dict[str, Any],
        reason: str | None,
        initiator: Initiator,
    ) -> tuple[TenantOperation, list[OperationStep]]:
        """一个操作和它的各步（还没写库），连同一条运营审计。"""
        entry = record(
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
                status="PENDING",
                attempts=0,
                next_attempt_at=utcnow(),
                rejected=False,
            )
            for i, (system, action) in enumerate(self.planner.plan(kind, params), start=1)
        ]
        return op, steps

    async def retry_now(self, operation_uuid: UUID, by: Who) -> dict[str, Any]:
        op = await self.session.scalar(
            select(TenantOperation).where(TenantOperation.operation_uuid == operation_uuid)
        )
        if op is None:
            raise NotFound("OPERATION_NOT_FOUND", "操作不存在")
        steps = await _steps(self.session, op)
        for s in steps:
            if s.status == "FAILED":
                s.next_attempt_at = utcnow()
        record(
            self.session,
            by,
            "tenant.retry",
            module=TENANT_MODULE,
            target=op.tenant_code,
            tenant_uuid=op.tenant_uuid,
        )
        return operation_view(op, steps)

    # ── 不属于某个操作的

    async def update(self, tenant_uuid: UUID, data: dict[str, Any], by: Who) -> dict[str, Any]:
        out = await self._uc_call("PATCH", f"/tenants/{tenant_uuid}", data, who=by)
        record(
            self.session,
            by,
            "tenant.update",
            module=TENANT_MODULE,
            target=out["code"],
            tenant_uuid=tenant_uuid,
            detail=data,
            result="OK",
        )
        return out  # type: ignore[no-any-return]

    async def reissue_admin_password(self, tenant_uuid: UUID, by: Who) -> dict[str, Any]:
        if (await self._sources([tenant_uuid])).get(tenant_uuid) == Initiator.SIGNUP:
            # 补发会替掉他自己设的密码，还会让运营人员拿到这个企业的管理员（用户中心也会拒绝）
            raise Conflict(
                "SIGNUP_TENANT", "自助注册的企业不补发临时密码：首个管理员的密码是他自己设的"
            )
        out = await self._uc_call("POST", f"/tenants/{tenant_uuid}/admin-password", who=by)
        # ★ 临时密码只在响应里：审计只记做了这件事
        record(
            self.session,
            by,
            "tenant.reissue_admin_password",
            module=TENANT_MODULE,
            target=out["admin"]["account"],
            tenant_uuid=tenant_uuid,
            result="OK",
        )
        return out  # type: ignore[no-any-return]


def _running() -> Conflict:
    return Conflict("OPERATION_RUNNING", "这个租户还有进行中的操作，等它做完再来")


def _guard_system(t: dict[str, Any], what: str) -> None:
    """系统租户不能停用、关闭：运营人员都靠它登录运营中心（用户中心也会拒绝，这里先挡、说清原因）。"""
    if t.get("is_system"):
        raise Conflict("SYSTEM_TENANT", f"系统租户不能{what}：运营人员靠它登录运营中心")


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
                "apps": create.get("apps"),
            }
        )
    if params.get("params"):
        detail["params"] = params["params"]
    if params.get("setup"):
        detail["setup"] = params["setup"]
    if params.get("system"):
        detail["system"] = params["system"]
    return detail or None


# ───────────────────────────── 后台任务


def _instance() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class OperationSweeper(Job):
    """每个实例都跑：分页取有到期步骤的操作，逐个抢租约推进。重启、某一步失败后都靠它接着做。"""

    type = "opscenter.operation_sweep"
    description = "推进租户操作（开通、停用、恢复、关闭、补建、补做初始化）的下一步"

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
        free = or_(TenantOperation.lease_until.is_(None), TenantOperation.lease_until < now)
        undone = select(OperationStep.id).where(
            OperationStep.operation_uuid == TenantOperation.operation_uuid,
            OperationStep.status != "DONE",
        )
        async with self._sessions() as s:
            due = list(
                await s.scalars(
                    select(TenantOperation.operation_uuid)
                    .join(
                        OperationStep,
                        OperationStep.operation_uuid == TenantOperation.operation_uuid,
                    )
                    .where(
                        TenantOperation.status == "RUNNING",
                        OperationStep.status != "DONE",
                        OperationStep.next_attempt_at <= now,
                        free,
                    )
                    .distinct()
                    .limit(20)
                )
            )
            # 步骤都做完了、却还没收尾的（收尾那一刻进程退出了）
            due += list(
                await s.scalars(
                    select(TenantOperation.operation_uuid)
                    .where(TenantOperation.status == "RUNNING", free, ~undone.exists())
                    .limit(20)
                )
            )
        done = 0
        # 逐个：每个操作各自领、各自推进（一步是一次跨系统调用），别的副本也在领
        for op_uuid in due:
            if await self._advance(op_uuid):
                done += 1
        return done

    async def _advance(self, op_uuid: UUID) -> bool:
        now = utcnow()
        async with self._sessions() as s:
            claimed = await s.execute(
                update(TenantOperation)
                .where(
                    TenantOperation.operation_uuid == op_uuid,
                    TenantOperation.status == "RUNNING",
                    or_(TenantOperation.lease_until.is_(None), TenantOperation.lease_until < now),
                )
                .values(lease_owner=self._owner, lease_until=now + self._lease)
            )
            await s.commit()
            if getattr(claimed, "rowcount", 0) != 1:
                return False  # 别的实例抢到了
            op = await s.scalar(
                select(TenantOperation).where(TenantOperation.operation_uuid == op_uuid)
            )
            assert op is not None
            try:
                return await self._runner.advance(s, op, lambda: self._extend(op_uuid))
            except Exception:
                logger.exception("推进租户操作 %s 出错", op_uuid)
                return False
            finally:
                await s.rollback()  # 出错时可能还锁着这一行，放锁用的是另一条连接
                await self._release(op_uuid)

    async def _extend(self, op_uuid: UUID) -> bool:
        return await self._mine(op_uuid, lease_until=utcnow() + self._lease)

    async def _release(self, op_uuid: UUID) -> None:
        """★ 只放自己的：租约过期后可能已经在别的实例手里。"""
        await self._mine(op_uuid, lease_owner=None, lease_until=None)

    async def _mine(self, op_uuid: UUID, **values: Any) -> bool:
        async with self._sessions() as s:
            changed = await s.execute(
                update(TenantOperation)
                .where(
                    TenantOperation.operation_uuid == op_uuid,
                    TenantOperation.lease_owner == self._owner,
                )
                .values(**values)
            )
            await s.commit()
            return getattr(changed, "rowcount", 0) == 1
