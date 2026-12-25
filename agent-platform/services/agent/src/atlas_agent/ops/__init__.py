from __future__ import annotations

from typing import TYPE_CHECKING

from atlas_opsapi import PREFIX, OpsGuard, OpsRoutes
from fastapi import APIRouter, FastAPI

from . import capacity, runtime_env
from . import setup as tenant_setup
from .lifecycle import AtlasTenantLifecycle

if TYPE_CHECKING:
    from ..settings import Settings

__all__ = ["mount_ops"]


def mount_ops(app: FastAPI, settings: Settings) -> None:
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    app.state.ops_guard = guard = OpsGuard(key)
    runtime = app.state.runtime_config
    app.state.general_agent_store = store = tenant_setup.TemplateStore(
        runtime.config, runtime.keys.general_agent
    )
    chooser = tenant_setup.ModelChooser(settings)
    app.state.general_agent_seeder = seeder = tenant_setup.GeneralAgentSeeder(
        settings, app.state.uc, runtime, store
    )
    app.state.setup_store = setup_store = tenant_setup.SetupStore(runtime.config, runtime.keys)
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
    )
    app.include_router(ops.router)
    own = APIRouter(prefix=PREFIX)
    own.include_router(capacity.CapacityOps)
    own.include_router(runtime_env.RuntimeEnvOps)
    own.include_router(tenant_setup.SetupContentOps)
    own.include_router(tenant_setup.GeneralAgentTemplateOps)
    app.include_router(own)
