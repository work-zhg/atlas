from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from atlas_appconfig import LiveParams
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes, TenantLifecycle
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..access.identity import IdentityRelay
from ..access.permissions import CachedPermissions, DataPermissions, UCDataPermissions
from ..db.models import Base, Entry, MemoryInstance, Revision, Topic
from ..db.session import get_sessionmaker
from ..errors import MemoryServiceError
from ..params import memory_config
from ..settings import get_settings
from . import instances, scopes

__all__ = ["create_app"]


def create_app(*, perms: DataPermissions | None = None) -> FastAPI:
    """perms 可注入 —— 测试用内存实现；不注入则按设置连用户中心。"""
    # 就绪探针、停机摘流
    drain = Drain()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # 系统参数（params.py）：没有的 key 登记一行，运营中心才看得到；读库里的值，
        # 之后跟着运营中心的修改刷新
        settings = get_settings()
        config = memory_config()
        await config.register()
        live = LiveParams(settings, config)
        await live.start()
        owned: UCDataPermissions | None = None
        if perms is None:
            owned = UCDataPermissions(settings.uc_base_url)
            app.state.perms = CachedPermissions(owned, settings.perm_cache_ttl_s)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            if owned is not None:
                await owned.aclose()

    app = FastAPI(title="Atlas Memory", version="0.1.0", lifespan=lifespan)
    if perms is not None:
        # 注入的实现不依赖生命周期（测试用 ASGITransport 时 lifespan 不会跑）
        app.state.perms = perms
    # 身份请求头透传：本请求里调用户中心都带上（access/identity.py）
    app.add_middleware(IdentityRelay)

    @app.exception_handler(MemoryServiceError)
    async def _error(_: Request, exc: MemoryServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.message,
                "code": exc.code,
                **({"context": exc.context} if exc.context else {}),
            },
        )

    drain.mount(app)

    app.include_router(scopes.router)
    app.include_router(instances.router)
    _mount_ops(app)
    return app


class MemoryTenantLifecycle(TenantLifecycle):
    """记忆服务的租户接入。新租户不用准备什么；删除只有数据库里的行（没有外部资源），
    用户中心里登记的数据权限随租户在用户中心里一起删。"""

    purge_order = (Revision, Entry, Topic, MemoryInstance)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None


def _mount_ops(app: FastAPI) -> None:
    """运营接口（/ops/v1）：租户的创建、删除，作用域定义（api/scopes.py）。"""
    settings = get_settings()
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    app.state.ops_guard = guard = OpsGuard(key)
    OpsRoutes.mount(
        app, guard, MemoryTenantLifecycle(get_sessionmaker(), base=Base), config=memory_config()
    )
