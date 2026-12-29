from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from urllib.parse import urlsplit
from uuid import UUID

from atlas_base import utcnow
from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind
from atlas_tenancy import TenantScope
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Account, AccountNaming, AccountRepository, LinkState
from ..accounts.policies import slug
from ..errors import CodeRepoError, Conflict, Unavailable
from ..i18n import t
from ..instances import HostFactory, HostKind, HostUser, Instance, InstanceRepository, PlatformGitea

__all__ = [
    "GitToken",
    "Outcome",
    "PlatformAccounts",
    "PlatformHost",
    "Subject",
    "SyncResult",
    "Tenant",
]

logger = logging.getLogger(__name__)

EVERYONE = "everyone"
TOKEN_NAME = "atlas-agent"
TOKEN_SCOPES = ["write:repository"]
_NAME_MAX = 40


@dataclass(frozen=True)
class PlatformHost:
    base_url: str
    token: SecretStr
    mail_domain: str

    @property
    def hint(self) -> str:
        return f"platform ••••{self.token.get_secret_value()[-4:]}"


@dataclass(frozen=True)
class Tenant:
    code: str
    name: str


@dataclass(frozen=True)
class Subject:
    uid: str
    account: str
    name: str
    active: bool


class Outcome(StrEnum):
    READY = "ready"
    SUSPENDED = "suspended"
    FAILED = "failed"


@dataclass(frozen=True)
class SyncResult:
    uid: str
    outcome: Outcome
    reason: str | None = None


@dataclass(frozen=True)
class GitToken:
    instance_uuid: UUID
    base_url: str
    path_prefix: str
    username: str
    token: SecretStr = field(repr=False)


def _username(org: str, subject: Subject) -> str:
    tail = hashlib.sha256(subject.uid.encode()).hexdigest()[:8]
    name = f"{org}-{slug(subject.account) or tail}"
    if len(name) > _NAME_MAX - 1:
        name = f"{name[: _NAME_MAX - 10].rstrip('-._')}-{tail}"
    return name


class PlatformAccounts:
    def __init__(
        self,
        session: AsyncSession,
        factory: HostFactory,
        kms: KmsClient,
        *,
        platform: PlatformHost | None,
        instance_key: str,
        account_key: str,
    ) -> None:
        self.session = session
        self.accounts = AccountRepository(session)
        self.instances = InstanceRepository(session)
        self._factory = factory
        self._kms = kms
        self._platform = platform
        self._instance_key = instance_key
        self._account_key = account_key

    async def sync(self, tenant: Tenant, subjects: Sequence[Subject]) -> list[SyncResult]:
        instance = await self._instance(tenant)
        host = await self._factory.platform(instance)
        org, team = await self._home(instance, host, tenant)
        accounts = await self.accounts.by_subjects(
            instance.instance_uuid, [s.uid for s in subjects]
        )
        results: list[SyncResult] = []
        # 逐个：Gitea 一次只能建、停一个账号；一个没成不挡后面的
        for subject in subjects:
            try:
                account = accounts.get(subject.uid)
                if subject.active:
                    await self._open(host, instance, org, team, subject, account)
                    results.append(SyncResult(subject.uid, Outcome.READY))
                else:
                    await self._suspend(host, account)
                    results.append(SyncResult(subject.uid, Outcome.SUSPENDED))
            except CodeRepoError as exc:
                logger.warning("给 %s 开通 Git 账号没成：%s", subject.uid, exc.message)
                results.append(SyncResult(subject.uid, Outcome.FAILED, exc.message))
            await self.session.commit()
        return results

    async def tokens_of(self, subject_uid: str) -> list[GitToken]:
        accounts = await self.accounts.tokens_of(subject_uid)
        instance = await self.instances.provided()
        if instance is None or instance.org is None:
            return []
        sealed = {
            a.username: a.token_kms
            for a in accounts
            if a.instance_uuid == instance.instance_uuid and a.token_kms
        }
        opened = await self._kms.decrypt_many(sealed.values())
        out: list[GitToken] = []
        for username, ciphertext in sealed.items():
            token = opened[ciphertext]
            if isinstance(token, KmsError):
                raise _kms_failed(token) from token
            prefix = f"{urlsplit(instance.base_url).path.rstrip('/')}/{instance.org}/"
            out.append(GitToken(instance.instance_uuid, instance.base_url, prefix, username, token))
        return out

    async def _instance(self, tenant: Tenant) -> Instance:
        platform = self._platform
        instance = await self.instances.provided()
        if platform is None:
            if instance is None:
                raise Conflict("PLATFORM_GIT_OFF", t("platform.notConfigured"))
            return instance
        if instance is None:
            instance = Instance(
                kind=HostKind.GITEA.value,
                name="平台 Git 服务",
                base_url=platform.base_url,
                credential_kms=await self._seal(self._instance_key, platform.token),
                credential_hint=platform.hint,
                agent_mail_domain=platform.mail_domain,
                created_by="platform",
                provided=True,
            )
            self.instances.add(instance)
            await self.session.commit()
            logger.info("给企业 %s 登记了平台 Git 服务", tenant.code)
        elif instance.base_url == platform.base_url and instance.credential_hint != platform.hint:
            instance.credential_kms = await self._seal(self._instance_key, platform.token)
            instance.credential_hint = platform.hint
            await self.session.commit()
        return instance

    async def _home(
        self, instance: Instance, host: PlatformGitea, tenant: Tenant
    ) -> tuple[str, str]:
        if instance.org and instance.everyone_team:
            return instance.org, instance.everyone_team
        mark = f"atlas:{TenantScope.require()}"
        # 逐个：组织名被别人占用了才试下一个
        for name in AccountNaming.alternatives(slug(tenant.code), auto=True):
            if await host.ensure_org(name, tenant.name, mark):
                instance.org = name
                instance.everyone_team = await host.ensure_team(name, EVERYONE)
                await self.session.commit()
                return name, instance.everyone_team
        raise Conflict("ORG_TAKEN", t("platform.orgTaken", tenant=tenant.code))

    async def _open(
        self,
        host: PlatformGitea,
        instance: Instance,
        org: str,
        team: str,
        subject: Subject,
        account: Account | None,
    ) -> None:
        if account is None:
            remote = await self._create(host, instance, org, subject)
            account = Account(
                instance_uuid=instance.instance_uuid,
                remote_user_id=remote.id,
                username=remote.username,
                subject_uid=subject.uid,
                state=LinkState.LINKED.value,
                created_by_platform=True,
                linked_by="platform",
                linked_at=utcnow(),
                suspended=remote.blocked,
            )
            self.accounts.add(account)
        if account.suspended:
            await host.resume_user(account.username)
            account.suspended = False
        if account.token_kms is None:
            await host.join_team(team, account.username)
            token = await host.issue_token(account.username, TOKEN_NAME, TOKEN_SCOPES)
            account.token_kms = await self._seal(self._account_key, token)
            account.token_at = utcnow()

    @staticmethod
    async def _suspend(host: PlatformGitea, account: Account | None) -> None:
        if account is None or account.suspended:
            return
        await host.block_user(account.remote_user_id)
        account.suspended = True

    @staticmethod
    async def _create(
        host: PlatformGitea, instance: Instance, org: str, subject: Subject
    ) -> HostUser:
        base = _username(org, subject)
        email = f"{subject.uid}@{instance.agent_mail_domain}"
        # 逐个：用户名被占用了才试下一个
        for name in AccountNaming.alternatives(base, auto=True):
            remote = await host.open_user(name, email, subject.name)
            if remote is not None:
                return remote
        raise Conflict("USERNAME_TAKEN", t("platform.usernameTaken", base=base))

    async def _seal(self, key: str, secret: SecretStr) -> str:
        try:
            return await self._kms.encrypt(key, secret)
        except KmsError as exc:
            raise _kms_failed(exc) from exc


def _kms_failed(exc: KmsError) -> Unavailable:
    if exc.kind is KmsErrorKind.UNAVAILABLE:
        return Unavailable("KMS_UNAVAILABLE", t("kms.unavailable"))
    return Unavailable("KMS_REJECTED", t("kms.failed", message=exc.message))
