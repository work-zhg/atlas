"""组合根：进程级共享的东西
（用户中心网关、授权快照和成员目录的缓存、KMS 客户端、调实例的 HTTP 连接池），
以及按一个会话装出各领域的服务。入口（接口、运维命令）都从这里取。

★ 领域之间的事件在这里接：实例断开（InstanceDisconnected）→ 账号领域删本实例的对应关系。
★ 适配器回报的连接状态用独立会话写回 cr_instance：请求本身失败回滚了，「令牌失效」也要留下。
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import httpx
from atlas_kmsclient import KmsClient
from atlas_tenancy import TenantScope, tenant_headers
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import AccessControl, MemberDirectory, SubjectGuard, UserCenterGateway
from .accounts import AccountService
from .db.session import get_sessionmaker
from .grants import GrantService
from .instances import Health, HostFactory, InstanceRegistry, InstanceRepository
from .keys import KeyService
from .settings import CodeRepoSettings

__all__ = ["CodeRepo"]


def _kms_headers() -> dict[str, str]:
    """透传租户：只进 KMS 的审计。"""
    return tenant_headers() if TenantScope.current() else {}


@dataclass
class CodeRepo:
    settings: CodeRepoSettings
    sessions: async_sessionmaker[AsyncSession]
    uc: UserCenterGateway
    access: AccessControl
    directory: MemberDirectory
    kms: KmsClient
    factory: HostFactory

    @classmethod
    def build(
        cls,
        settings: CodeRepoSettings,
        *,
        uc_transport: httpx.AsyncBaseTransport | None = None,
        host_transport: httpx.AsyncBaseTransport | None = None,
        kms: KmsClient | None = None,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> CodeRepo:
        """uc_transport、host_transport、kms 可注入（测试）。"""
        uc = UserCenterGateway(
            settings.uc_base_url,
            app_code=settings.uc_app_code,
            data_code=settings.uc_data_code,
            timeout=settings.uc_timeout_s,
            transport=uc_transport,
        )
        kms = kms or KmsClient.http(
            settings.kms_url, caller=settings.uc_app_code, headers=_kms_headers
        )
        repo = cls(
            settings=settings,
            sessions=sessions or get_sessionmaker(),
            uc=uc,
            access=AccessControl(
                uc, ttl=settings.authz_ttl_s, internal_caller=settings.internal_caller
            ),
            directory=MemberDirectory(uc, ttl=settings.directory_ttl_s),
            kms=kms,
            factory=HostFactory(
                kms,
                timeout=settings.host_timeout_s,
                max_pages=settings.host_max_pages,
                transport=host_transport,
            ),
        )
        repo.factory.health_sink = repo.report_health
        return repo

    async def aclose(self) -> None:
        await self.uc.aclose()
        await self.factory.aclose()
        await self.kms.aclose()

    async def report_health(self, instance_uuid: UUID, health: Health, reason: str | None) -> None:
        async with self.sessions() as session:
            await InstanceRepository(session).set_health(instance_uuid, health, reason)
            await session.commit()

    # ── 按会话装出各领域

    def registry(self, session: AsyncSession) -> InstanceRegistry:
        return InstanceRegistry(
            session,
            self.factory,
            self.kms,
            kms_key=self.settings.kms_key,
            on_disconnect=[AccountService.on_instance_disconnected],
        )

    def accounts(self, session: AsyncSession) -> AccountService:
        return AccountService(session, self.registry(session), self.directory)

    def keys(self, session: AsyncSession) -> KeyService:
        accounts = self.accounts(session)
        return KeyService(accounts.registry, accounts)

    def grants(self, session: AsyncSession) -> GrantService:
        accounts = self.accounts(session)
        return GrantService(accounts.registry, accounts, self.directory)

    def guard(self) -> SubjectGuard:
        return SubjectGuard(self.directory)
