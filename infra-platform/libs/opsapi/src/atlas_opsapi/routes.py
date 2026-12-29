from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, TypedDict
from uuid import UUID

from atlas_appconfig import AppConfig, ConfigRoutes, ConfigScope
from atlas_base import said
from atlas_jobs import JobRoutes, JobScheduler
from atlas_tenancy import PurgeReport, TenantScope
from fastapi import APIRouter, FastAPI, HTTPException, Request

from .guard import OpsGuard
from .i18n import t
from .lifecycle import Rejected, TenantLifecycle
from .setup import SetupContext, SetupItemOut, SetupOutcomeOut, SetupRunner, TenantBasics
from .stamp import OperatorStamp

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
        self._guard = guard
        self._lifecycle = lifecycle
        self._setup = SetupRunner(lifecycle.setup_ledger())
        self.router = APIRouter(prefix=PREFIX, tags=["ops"])
        self.router.add_api_route("/tenants/{tenant_uuid}", self.create, methods=["PUT"])
        self.router.add_api_route("/tenants/{tenant_uuid}", self.delete, methods=["DELETE"])
        self.router.add_api_route("/tenant-setup", self.setup_items, methods=["GET"])
        if config is not None:
            self.router.include_router(
                ConfigRoutes(
                    config,
                    guard,
                    scope=ConfigScope.SYSTEM,
                    prefix="/configs",
                    who=OperatorStamp.shown,
                ).router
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
        ops = cls(guard, lifecycle, config=config, jobs=jobs)
        app.include_router(ops.router)
        return ops

    def dependency(self) -> Any:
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
            raise HTTPException(409, said(exc)) from exc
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
            raise HTTPException(409, said(exc)) from exc
        return _report_out(report)


@dataclass(frozen=True)
class _CreateBody:
    params: dict[str, Any]
    setup: dict[str, bool]
    basics: TenantBasics


_CREATE_FIELDS = frozenset({"params", "setup", "basics"})


def _create_body(body: bytes) -> _CreateBody:
    if not body.strip():
        return _CreateBody({}, {}, TenantBasics())
    try:
        value = json.loads(body)
    except ValueError as exc:
        raise HTTPException(422, t("create.notJson")) from exc
    if not isinstance(value, dict):
        raise HTTPException(422, t("create.notObject"))
    unknown = sorted(set(value) - _CREATE_FIELDS)
    if unknown:
        raise HTTPException(422, t("create.unknownFields", fields=unknown))
    params = value.get("params") or {}
    if not isinstance(params, dict):
        raise HTTPException(422, t("create.paramsNotObject"))
    setup = value.get("setup") or {}
    if not isinstance(setup, dict) or not all(isinstance(v, bool) for v in setup.values()):
        raise HTTPException(422, t("create.setupShape"))
    try:
        basics = TenantBasics.parse(value.get("basics"))
    except ValueError as exc:
        raise HTTPException(422, said(exc)) from exc
    return _CreateBody(params, setup, basics)
