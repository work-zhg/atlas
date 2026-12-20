"""运营接口（c4-model/agent/code-ops.html）：运营中心经它管 Atlas，统一挂在 /ops/v1。

通用的部分在运营接口库（atlas_opsapi）：签名校验、租户的创建和删除（数据库里的行分批删）、
系统参数（应用配置库 · SYSTEM）和系统任务（定时任务库）两组接口。这里只接上 Atlas 特有的：

    lifecycle.py    创建时记份额；删除时数据库之外还要删什么（沙箱、文件）
    setup.py        新租户初始化：通用助手、系统功能模型；通用助手的配置
    capacity.py     容量契约：总容量、各租户的份额和用量
    runtime_env.py  运行环境契约：沙箱模板

★ 网关不转发 /ops/ 前缀：运营中心在集群内直连。原来按 sandbox:manage、config:manage、job:manage
  判的管理接口都移到这里，Atlas 里不再有平台级的操作码。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas_opsapi import PREFIX, OpsGuard, OpsRoutes
from fastapi import APIRouter, FastAPI

from ..instance import instance_id
from . import capacity, runtime_env
from . import setup as tenant_setup
from .lifecycle import AtlasTenantLifecycle

if TYPE_CHECKING:
    from ..config import Settings

__all__ = ["mount_ops"]


def mount_ops(app: FastAPI, settings: Settings) -> None:
    """建 OpsGuard 放到 app.state，挂上 /ops/v1。要在 uc、capacity、runtime_config、jobs 都放上
    app.state 之后调。"""
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    app.state.ops_guard = guard = OpsGuard(key)
    runtime = app.state.runtime_config
    # 通用助手的配置：创建智能体的模板也取它（api/v1/agents.py）
    app.state.general_agent_store = store = tenant_setup.TemplateStore(
        runtime.config, runtime.keys.general_agent
    )
    chooser = tenant_setup.ModelChooser(settings)
    # 租户设置里的一键创建也用它（api/v1/tenant_settings.py）
    app.state.general_agent_seeder = seeder = tenant_setup.GeneralAgentSeeder(
        settings, app.state.uc, runtime, store
    )
    app.state.setup_store = setup_store = tenant_setup.SetupStore(runtime.config, runtime.keys)
    # ★ 顺序：先装技能、登记 MCP 服务，通用助手才带得上
    setup_items = (
        tenant_setup.SkillsItem(settings, setup_store),
        tenant_setup.McpServicesItem(settings, setup_store),
        tenant_setup.GeneralAgentItem(seeder, chooser),
        tenant_setup.ServiceModelItem(settings, chooser, store),
    )
    ops = OpsRoutes(
        guard,
        AtlasTenantLifecycle(app.state.capacity, settings, setup_items=setup_items),
        config=app.state.runtime_config.config,
        jobs=app.state.jobs,
        instance=instance_id(),  # 和 run 租约的 owner 一致
    )
    app.include_router(ops.router)
    own = APIRouter(prefix=PREFIX)
    own.include_router(capacity.router)
    own.include_router(runtime_env.router)
    own.include_router(tenant_setup.router)
    app.include_router(own)
