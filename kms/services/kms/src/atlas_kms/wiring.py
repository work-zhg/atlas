"""组合根：进程级共享的东西（根密钥、解开的材料、会话工厂、用户中心的授权快照缓存），
以及按一个会话装出各领域的服务。入口（接口、运维命令、定时任务）都从这里取。"""

from __future__ import annotations

from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import AccessControl, AuthzCache, UserCenterGateway
from .audit import AuditLog
from .crypto import CryptoService
from .db.session import get_sessionmaker
from .keys import KeyLifecycle, KeyRepository, RotationPolicy
from .material import FileRootKeyring, MaterialCache, MaterialVault, RootKeyring
from .settings import KmsSettings

__all__ = ["Kms"]


@dataclass
class Kms:
    settings: KmsSettings
    keyring: RootKeyring
    materials: MaterialCache
    sessions: async_sessionmaker[AsyncSession]
    uc: UserCenterGateway
    authz: AuthzCache

    @classmethod
    def build(
        cls,
        settings: KmsSettings,
        *,
        keyring: RootKeyring | None = None,
        uc_transport: httpx.AsyncBaseTransport | None = None,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> Kms:
        """keyring 不给就读 settings.root_keys_file。

        文件里一把根密钥都没有时这里就失败，不带病运行。
        """
        uc = UserCenterGateway(
            settings.uc_base_url,
            app_code=settings.uc_app_code,
            data_code=settings.uc_data_code,
            timeout=settings.uc_timeout_s,
            transport=uc_transport,
        )
        return cls(
            settings=settings,
            keyring=keyring or FileRootKeyring(settings.root_keys_file),
            materials=MaterialCache(),
            sessions=sessions or get_sessionmaker(),
            uc=uc,
            authz=AuthzCache(uc, ttl=settings.authz_cache_s, audit_op=settings.audit_operation),
        )

    @property
    def policy(self) -> RotationPolicy:
        """轮换周期是系统参数：每次按当前的值（运营改了，下一轮检查就按新的）。"""
        return RotationPolicy(self.settings.rotation_days)

    async def aclose(self) -> None:
        await self.uc.aclose()

    # ── 按会话装出各领域

    def vault(self, session: AsyncSession) -> MaterialVault:
        return MaterialVault(session, self.keyring, self.materials)

    def keys(self, session: AsyncSession) -> KeyRepository:
        return KeyRepository(session)

    def lifecycle(self, session: AsyncSession) -> KeyLifecycle:
        s = self.settings
        return KeyLifecycle(
            session,
            self.vault(session),
            self.policy,
            destroy_days=(s.destroy_min_days, s.destroy_max_days),
        )

    def crypto(self, session: AsyncSession) -> CryptoService:
        return CryptoService(self.vault(session), max_plaintext=self.settings.max_plaintext)

    def access(self, session: AsyncSession) -> AccessControl:
        return AccessControl(session, self.authz)

    def audit(self, session: AsyncSession) -> AuditLog:
        return AuditLog(session)
