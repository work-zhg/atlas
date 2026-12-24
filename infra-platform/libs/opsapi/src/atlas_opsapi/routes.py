"""运营接口的路由，统一挂在 /ops/v1（网关不转发这个前缀）。

    PUT    /ops/v1/tenants/{tenant_uuid}    创建：{params, setup, basics} —— 开通时给本系统
                                            填的参数、初始化开关、企业基本信息；
                                            返回每个初始化项的结果
    DELETE /ops/v1/tenants/{tenant_uuid}    删一批：{deleted, remaining}；remaining 为真就再调一次
    GET    /ops/v1/tenant-setup             本系统的初始化项（编码、名字、说明、默认开不开）
    /ops/v1/configs                         系统参数（应用配置库的管理接口，scope=SYSTEM）
    /ops/v1/jobs                            系统任务（定时任务库的管理接口）

★ 每个请求先过 OpsGuard 验签名，只读的也验。宿主自己的运营接口用 ops.dependency() 挂进来。
★ 被拒绝（参数错、前置条件不满足）回 409，运营中心按「要人看」处理，不反复重试。
★ 没有停用、恢复：业务系统不知道租户状态（见 lifecycle.py）。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, TypedDict
from uuid import UUID

from atlas_appconfig import AppConfig, ConfigRoutes, ConfigScope
from atlas_jobs import JobRoutes, JobScheduler
from atlas_tenancy import PurgeReport, TenantScope
from fastapi import APIRouter, FastAPI, HTTPException, Request

from .guard import OpsGuard
from .lifecycle import Rejected, TenantLifecycle
from .setup import SetupContext, SetupItemOut, SetupOutcomeOut, SetupRunner, TenantBasics

__all__ = ["PREFIX", "OpsRoutes"]

logger = logging.getLogger(__name__)

PREFIX = "/ops/v1"


class TenantPurgeOut(TypedDict):
    deleted: dict[str, int]
    remaining: bool


def _report_out(report: PurgeReport) -> TenantPurgeOut:
    return {"deleted": dict(report.deleted), "remaining": report.remaining}


class TenantCreatedOut(TypedDict):
    tenant_uuid: str
    setup: list[SetupOutcomeOut]


class OpsRoutes:
    def __init__(
        self,
        guard: OpsGuard,
        lifecycle: TenantLifecycle,
        *,
        config: AppConfig | None = None,
        jobs: JobScheduler | None = None,
    ) -> None:
        """jobs：给了就挂系统任务接口，并接上建在宿主库里的状态板，多副本时列得出全部实例。"""
        self._guard = guard
        self._lifecycle = lifecycle
        self._setup = SetupRunner(lifecycle.setup_ledger())
        self.router = APIRouter(prefix=PREFIX, tags=["ops"])
        self.router.add_api_route("/tenants/{tenant_uuid}", self.create, methods=["PUT"])
        self.router.add_api_route("/tenants/{tenant_uuid}", self.delete, methods=["DELETE"])
        self.router.add_api_route("/tenant-setup", self.setup_items, methods=["GET"])
        if config is not None:
            self.router.include_router(
                ConfigRoutes(config, guard, scope=ConfigScope.SYSTEM, prefix="/configs").router
            )
        if jobs is not None:
            jobs.share(lifecycle.job_board())
            self.router.include_router(JobRoutes(jobs, guard, prefix="/jobs").router)

    @classmethod
    def mount(
        cls,
        app: FastAPI,
        guard: OpsGuard,
        lifecycle: TenantLifecycle,
        *,
        config: AppConfig | None = None,
        jobs: JobScheduler | None = None,
    ) -> OpsRoutes:
        """建好并挂到宿主上；返回它，宿主自己的运营接口可以接着挂进 ops.router。"""
        ops = cls(guard, lifecycle, config=config, jobs=jobs)
        app.include_router(ops.router)
        return ops

    def dependency(self) -> Any:
        """宿主自己的运营接口挂上它：先验签名，拿到 OperatorStamp。"""
        return self._guard.dependency()

    async def setup_items(self, request: Request) -> list[SetupItemOut]:
        await self._guard.verify(request)
        return [item.view() for item in self._lifecycle.setup_items]

    async def create(self, tenant_uuid: UUID, request: Request) -> TenantCreatedOut:
        stamp = await self._guard.verify(request)
        body = _create_body(await request.body())
        logger.info(
            "运营接口：创建租户 %s（%s，步骤 %s）", tenant_uuid, stamp.who, stamp.idempotency_key
        )
        ctx = SetupContext(tenant_uuid, body.basics, stamp)
        try:
            with TenantScope.enter(tenant_uuid):
                await self._lifecycle.create(tenant_uuid, body.params)
                outcomes = await self._setup.run(self._lifecycle.setup_items, ctx, body.setup)
        except Rejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"tenant_uuid": str(tenant_uuid), "setup": [o.view() for o in outcomes]}

    async def delete(self, tenant_uuid: UUID, request: Request) -> TenantPurgeOut:
        stamp = await self._guard.verify(request)
        logger.info(
            "运营接口：删除租户 %s 的数据（%s，步骤 %s）",
            tenant_uuid,
            stamp.who,
            stamp.idempotency_key,
        )
        try:
            report = await self._lifecycle.delete(tenant_uuid)
        except Rejected as exc:
            raise HTTPException(409, str(exc)) from exc
        return _report_out(report)


@dataclass(frozen=True)
class _CreateBody:
    params: dict[str, Any]
    setup: dict[str, bool]
    basics: TenantBasics


_CREATE_FIELDS = frozenset({"params", "setup", "basics"})


def _create_body(body: bytes) -> _CreateBody:
    """{params, setup, basics}，三样都可以不给。不认识的字段一律拒绝：旧格式（参数直接放在最外层）
    会被认出来，不会悄悄丢掉参数。"""
    if not body.strip():
        return _CreateBody({}, {}, TenantBasics())
    try:
        value = json.loads(body)
    except ValueError as exc:
        raise HTTPException(422, "创建请求不是合法的 JSON") from exc
    if not isinstance(value, dict):
        raise HTTPException(422, "创建请求必须是 JSON 对象")
    unknown = sorted(set(value) - _CREATE_FIELDS)
    if unknown:
        fields = ", ".join(unknown)
        raise HTTPException(422, f"创建请求里有不认识的字段：{fields}（参数放在 params 里）")
    params = value.get("params") or {}
    if not isinstance(params, dict):
        raise HTTPException(422, "params 必须是 JSON 对象")
    setup = value.get("setup") or {}
    if not isinstance(setup, dict) or not all(isinstance(v, bool) for v in setup.values()):
        raise HTTPException(422, "setup 必须是「初始化项编码 → true / false」")
    try:
        basics = TenantBasics.parse(value.get("basics"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _CreateBody(params, setup, basics)
