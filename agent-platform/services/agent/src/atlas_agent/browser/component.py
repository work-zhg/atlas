from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..db.session import get_sessionmaker
from ..params import RuntimeConfig
from .daemon import DaemonClient, ViewKey
from .host import BrowserAddon, BrowserHosts, CliBrowserHost, HostRegistry, NativeBrowserHost
from .login import KeyRing, LoginVault, StateCipher

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..db.models import Thread
    from ..sandbox.component import SandboxComponent
    from ..settings import Settings

__all__ = ["BrowserComponent", "browser_configured", "refresh_in_background"]

logger = logging.getLogger(__name__)

_BACKGROUND: set[asyncio.Task[Any]] = set()


def browser_configured(settings: Settings) -> bool:
    return bool(settings.browser_state_keys) and bool(
        settings.browser_view_secret.get_secret_value()
    )


@dataclass
class BrowserComponent:
    vault: LoginVault
    registry: HostRegistry
    daemon: DaemonClient
    keys: ViewKey
    addon: BrowserAddon
    hosts: BrowserHosts
    view_port: int

    @classmethod
    def attach(
        cls,
        settings: Settings,
        sandbox: SandboxComponent,
        *,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> BrowserComponent | None:
        if not browser_configured(settings):
            return None
        sessions = sessions or get_sessionmaker()
        vault = LoginVault(sessions, StateCipher(KeyRing(settings.browser_state_keys)))
        registry = HostRegistry(sessions)
        daemon = DaemonClient(sandbox.exec)
        keys = ViewKey(settings.browser_view_secret)
        addon = BrowserAddon(daemon, vault, registry, keys)
        sandbox.provisioning.register_addon(addon)
        config = RuntimeConfig(settings, sessions)
        hosts = BrowserHosts(
            native=NativeBrowserHost(sandbox.native),
            cli=CliBrowserHost(sandbox.provisioning),
            registry=registry,
            addon=addon,
            daemon=daemon,
            config=config.browser_config,
        )
        return cls(vault, registry, daemon, keys, addon, hosts, settings.browser_view_port)


def refresh_in_background(settings: Settings, thread: Thread) -> None:
    async def work() -> None:
        from ..redisx import shared_redis
        from ..sandbox.component import SandboxComponent

        try:
            sandbox = SandboxComponent.build(settings, shared_redis())
            browser = BrowserComponent.attach(settings, sandbox)
            if browser is not None:
                await browser.hosts.refresh(thread)
        except Exception:
            logger.warning("会话 %s 刷新登录态失败", thread.thread_uuid, exc_info=True)

    task = asyncio.get_running_loop().create_task(work())
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)
