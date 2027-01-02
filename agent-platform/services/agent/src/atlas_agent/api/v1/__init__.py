from fastapi import APIRouter, Depends

from ...auth.dependency import current_principal
from . import (
    agents,
    app_workspaces,
    auth,
    bots,
    browser,
    catalog,
    credentials,
    descriptions,
    devices,
    directory,
    instructions,
    memories,
    meta,
    notifications,
    previews,
    runs,
    scheduled_tasks,
    service_models,
    tenant_settings,
    threads,
    workspace,
)

router = APIRouter(prefix="/v1")
_authed = [Depends(current_principal)]
router.include_router(auth.router, dependencies=_authed)
router.include_router(meta.router, dependencies=_authed)
router.include_router(agents.router, dependencies=_authed)
router.include_router(bots.router, dependencies=_authed)
router.include_router(notifications.router, dependencies=_authed)
router.include_router(scheduled_tasks.router, dependencies=_authed)
router.include_router(threads.router, dependencies=_authed)
router.include_router(runs.router, dependencies=_authed)
router.include_router(memories.router, dependencies=_authed)
router.include_router(instructions.router, dependencies=_authed)
router.include_router(catalog.router, dependencies=_authed)
router.include_router(descriptions.router, dependencies=_authed)
router.include_router(previews.router)
router.include_router(directory.router, dependencies=_authed)
router.include_router(service_models.router, dependencies=_authed)
router.include_router(tenant_settings.TenantSettingsRoutes, dependencies=_authed)
router.include_router(credentials.router, dependencies=_authed)
router.include_router(workspace.router, dependencies=_authed)
router.include_router(app_workspaces.router, dependencies=_authed)
router.include_router(app_workspaces.unattended_router)
router.include_router(devices.router, dependencies=_authed)
router.include_router(browser.router, dependencies=_authed)
router.include_router(browser.ws_router)

__all__ = ["router"]
