from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from atlas_lifecycle import Drain
from atlas_servicekit import Failure, ServiceParams, install, legacy_detail
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..access.control import AccessControl
from ..access.usercenter import UserCenterGateway
from ..check.package import ScanBlocked
from ..params import skill_config
from ..settings import get_settings
from . import admin, internal
from .ops import mount_ops

__all__ = ["create_app"]


def _legacy(failure: Failure) -> dict[str, Any]:
    """过渡期的旧字段：包检查没过的，layer、hits 原来在最外层。"""
    blocked = failure.details if failure.code == ScanBlocked.default_code else {}
    return {**legacy_detail(failure), **blocked}


def create_app(
    *,
    storage: Any = None,
    uc: UserCenterGateway | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    """storage、uc 可注入 —— 测试用 moto 桶、接替身的用户中心网关；不注入则按设置构造。"""
    settings = get_settings()
    # 就绪探针、停机摘流
    drain = Drain()
    owned = uc is None
    gateway = uc or UserCenterGateway(
        settings.uc_base_url, app_code=settings.uc_app_code, snapshot_ttl_s=settings.authz_ttl_s
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # 系统参数（params.py）：没有的 key 登记一行，运营中心才看得到；读库里的值，
        # 之后跟着运营中心的修改刷新
        config = skill_config()
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            if owned:
                await gateway.aclose()

    app = FastAPI(title="Atlas Skill", version="0.1.0", lifespan=lifespan)
    app.state.access = AccessControl(gateway)
    if storage is not None:
        app.state.storage = storage
    if cors_origins:
        # BFF 上线前，管理页由浏览器直连（设计 §13.3）
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    drain.mount(app)

    app.include_router(internal.router)
    app.include_router(admin.router)
    # 运营接口：技能市场，租户的停用、恢复、删除
    mount_ops(app)
    # 请求号、访问日志、指标、错误翻译
    install(app, legacy=_legacy)
    # 每个请求从「没有租户」开始，由 deps.verified_tenant 进入
    app.add_middleware(TenantIsolation)
    return app
