from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import httpx
from atlas_kmsclient import KmsClient
from atlas_netguard import AddressGuard, AddressPolicy
from atlas_tenancy import TenantScope, tenant_headers
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import AccessControl, MemberDirectory, SubjectGuard, UserCenterGateway
from .accounts import AccountService
from .db.session import get_sessionmaker
from .grants import GrantService
from .instances import Health, HostFactory, InstanceRegistry, InstanceRepository
from .keys import KeyService
from .platform import PlatformAccounts, PlatformHost
from .repos import Adoption, Pushes, RepoLimits, Repos
from .settings import CodeRepoSettings

__all__ = ["CodeRepo"]


def _kms_headers() -> dict[str, str]:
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
    pushes: Pushes

    @classmethod
    def build(
        cls,
        settings: CodeRepoSettings,
        *,
        uc_transport: httpx.AsyncBaseTransport | None = None,
        host_transport: httpx.AsyncBaseTransport | None = None,
        push_transport: httpx.AsyncBaseTransport | None = None,
        kms: KmsClient | None = None,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> CodeRepo:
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
                guard=AddressGuard(
                    AddressPolicy.of(
                        public_only=False,
                        denied=[*settings.platform_networks, *settings.host_denied_networks],
                        allowed=settings.host_allowed_networks,
                    )
                ),
                transport=host_transport,
            ),
            pushes=Pushes(
                callback_url=settings.push_callback_url,
                key=settings.push_key,
                targets=settings.push_targets,
                caller=settings.uc_app_code,
                transport=push_transport,
            ),
        )
        repo.factory.health_sink = repo.report_health
        return repo

    async def aclose(self) -> None:
        await self.pushes.aclose()
        await self.uc.aclose()
        await self.factory.aclose()
        await self.kms.aclose()

    async def report_health(self, instance_uuid: UUID, health: Health, reason: str | None) -> None:
        async with self.sessions() as session:
            await InstanceRepository(session).set_health(instance_uuid, health, reason)
            await session.commit()

    def registry(self, session: AsyncSession) -> InstanceRegistry:
        return InstanceRegistry(
            session,
            self.factory,
            self.kms,
            kms_key=self.settings.kms_key,
            on_disconnect=[
                AccountService.on_instance_disconnected,
                Repos.on_instance_disconnected,
            ],
        )

    def accounts(self, session: AsyncSession) -> AccountService:
        return AccountService(session, self.registry(session), self.directory)

    def keys(self, session: AsyncSession) -> KeyService:
        accounts = self.accounts(session)
        return KeyService(accounts.registry, accounts)

    def grants(self, session: AsyncSession) -> GrantService:
        accounts = self.accounts(session)
        return GrantService(accounts.registry, accounts, self.directory)

    def platform(self, session: AsyncSession) -> PlatformAccounts:
        s = self.settings
        url, token = s.platform_gitea_url.strip().rstrip("/"), s.platform_gitea_token
        return PlatformAccounts(
            session,
            self.factory,
            self.kms,
            platform=PlatformHost(url, token, s.platform_gitea_mail_domain)
            if url and token
            else None,
            instance_key=s.kms_key,
            account_key=s.kms_account_key,
        )

    def _repo_limits(self) -> RepoLimits:
        s = self.settings
        return RepoLimits(
            max_files=s.repo_max_files,
            max_commit_bytes=s.repo_commit_max_bytes,
            max_large_bytes=s.repo_large_max_bytes,
            max_total_bytes=s.repo_total_max_gb * 1024**3,
        )

    def repos(self, session: AsyncSession) -> Repos:
        return Repos(session, self.factory, self._repo_limits(), self.pushes)

    def adoption(self, session: AsyncSession) -> Adoption:
        return Adoption(session, self.factory, self._repo_limits(), self.pushes)

    def guard(self) -> SubjectGuard:
        return SubjectGuard(self.directory)
