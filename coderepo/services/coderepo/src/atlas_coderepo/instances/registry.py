from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit
from uuid import UUID

from atlas_base import joined
from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Conflict, Invalid, NotFound, Unavailable
from ..i18n import t
from .adapters import github_org
from .credential import HostCredential
from .factory import HostFactory
from .host import CodeHost, HostInfo
from .kinds import HostKind, HumanUsernameRule
from .model import HEALTH_TEXT, Health, Instance
from .repository import InstanceRepository

__all__ = [
    "ConnectSpec",
    "DisconnectHandler",
    "InstanceDisconnected",
    "InstancePatch",
    "InstanceRegistry",
]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InstanceDisconnected:
    instance_uuid: UUID
    tenant_uuid: UUID


DisconnectHandler = Callable[[AsyncSession, InstanceDisconnected], Awaitable[None]]


@dataclass(frozen=True)
class ConnectSpec:
    kind: HostKind
    base_url: str
    secret: str = field(repr=False)
    name: str = ""
    github_app_id: int | None = None
    github_installation_id: int | None = None
    human_username_rule: HumanUsernameRule = HumanUsernameRule.SAME_AS_ACCOUNT
    agent_prefix: str = "atlas-"
    agent_mail_domain: str = ""


@dataclass(frozen=True)
class InstancePatch:
    name: str | None = None
    human_username_rule: HumanUsernameRule | None = None
    agent_prefix: str | None = None
    agent_mail_domain: str | None = None


def normalize_url(kind: HostKind, raw: str) -> str:
    url = (raw or "").strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Invalid("BAD_URL", t("instance.badUrl"))
    if kind is HostKind.GITLAB and parts.hostname == "gitlab.com":
        raise Invalid(
            "GITLAB_COM_UNSUPPORTED",
            t("instance.selfHostedOnly"),
        )
    if kind is HostKind.GITHUB:
        github_org(url)
    return url


class InstanceRegistry:
    def __init__(
        self,
        session: AsyncSession,
        factory: HostFactory,
        kms: KmsClient,
        *,
        kms_key: str,
        on_disconnect: list[DisconnectHandler] | None = None,
    ) -> None:
        self.session = session
        self.repo = InstanceRepository(session)
        self._factory = factory
        self._kms = kms
        self._kms_key = kms_key
        self._on_disconnect = on_disconnect or []

    async def list(self) -> list[Instance]:
        return await self.repo.list()

    async def get(self, instance_uuid: UUID) -> Instance:
        inst = await self.repo.get(instance_uuid)
        if inst is None:
            raise NotFound("INSTANCE_NOT_FOUND", t("instance.missing"))
        return inst

    async def host(self, instance: Instance, *, write: bool = False) -> CodeHost:
        if write and not instance.writable():
            raise Conflict(
                "INSTANCE_NOT_WRITABLE",
                t(
                    "instance.notWritable",
                    instance=instance.title,
                    reason=instance.problem or HEALTH_TEXT[instance.health_state],
                ),
                health=instance.health,
            )
        return await self._factory.build(instance)

    async def test_spec(self, spec: ConnectSpec) -> HostInfo:
        base_url = normalize_url(spec.kind, spec.base_url)
        if not spec.secret.strip():
            raise Invalid("SECRET_REQUIRED", t("instance.secretRequired"))
        host = self._factory.build_raw(
            spec.kind,
            base_url,
            spec.secret.strip(),
            github_app_id=spec.github_app_id,
            github_installation_id=spec.github_installation_id,
        )
        return await host.info()

    async def test(self, instance: Instance) -> HostInfo:
        host = await self._factory.build(instance)
        return await host.info()

    async def connect(self, spec: ConnectSpec, actor_uid: str) -> Instance:
        base_url = normalize_url(spec.kind, spec.base_url)
        spec = replace(spec, base_url=base_url, secret=spec.secret.strip())
        if spec.kind is not HostKind.GITHUB and not spec.agent_mail_domain.strip():
            raise Invalid("MAIL_DOMAIN_REQUIRED", t("instance.mailDomainRequired"))
        if await self.repo.by_url(base_url) is not None:
            raise Conflict("INSTANCE_EXISTS", t("instance.exists", base_url=base_url))
        info = await self.test_spec(spec)
        _require_usable(info)
        inst = Instance(
            kind=spec.kind.value,
            name=(spec.name or "").strip() or _default_name(spec.kind, base_url),
            base_url=base_url,
            ssh_endpoint=info.ssh_endpoint,
            credential=await self._credential(spec, info),
            human_username_rule=spec.human_username_rule.value,
            agent_prefix=_prefix(spec.agent_prefix),
            agent_mail_domain=spec.agent_mail_domain.strip().lstrip("@"),
            health=Health.OK.value,
            created_by=actor_uid,
        )
        self.repo.add(inst)
        await self.repo.save()
        logger.info("接入实例 %s（%s）", inst.name, base_url)
        return inst

    async def update(self, instance: Instance, patch: InstancePatch) -> Instance:
        if patch.name is not None:
            if not patch.name.strip():
                raise Invalid("NAME_REQUIRED", t("instance.nameRequired"))
            instance.name = patch.name.strip()
        if patch.human_username_rule is not None:
            instance.human_username_rule = patch.human_username_rule.value
        if patch.agent_prefix is not None:
            instance.agent_prefix = _prefix(patch.agent_prefix)
        if patch.agent_mail_domain is not None:
            instance.agent_mail_domain = patch.agent_mail_domain.strip().lstrip("@")
        await self.repo.save()
        return instance

    async def replace_credential(
        self,
        instance: Instance,
        secret: str,
        *,
        github_installation_id: int | None = None,
    ) -> HostInfo:
        spec = ConnectSpec(
            kind=instance.host_kind,
            base_url=instance.base_url,
            secret=secret.strip(),
            github_app_id=instance.github_app_id,
            github_installation_id=github_installation_id or instance.github_installation_id,
        )
        info = await self.test_spec(spec)
        _require_usable(info)
        instance.credential = await self._credential(spec, info)
        instance.ssh_endpoint = info.ssh_endpoint or instance.ssh_endpoint
        instance.health = Health.OK.value
        instance.problem = None
        instance.health_since = None
        await self.repo.save()
        return info

    async def disconnect(self, instance: Instance) -> None:
        event = InstanceDisconnected(instance.instance_uuid, instance.tenant_uuid)
        # 逐个：登记的几个领域按先后处理同一个事件
        for handler in self._on_disconnect:
            await handler(self.session, event)
        await self.repo.delete(instance)
        logger.info("断开实例 %s（%s）", instance.name, instance.base_url)

    async def _credential(self, spec: ConnectSpec, info: HostInfo) -> HostCredential:
        github = spec.kind is HostKind.GITHUB
        return HostCredential.of(
            info,
            secret=spec.secret,
            sealed=await self._seal(spec.secret),
            github_app_id=spec.github_app_id if github else None,
            github_installation_id=spec.github_installation_id if github else None,
        )

    async def _seal(self, secret: str) -> str:
        try:
            return await self._kms.encrypt(self._kms_key, secret)
        except KmsError as exc:
            if exc.kind is KmsErrorKind.UNAVAILABLE:
                raise Unavailable("KMS_UNAVAILABLE", t("kms.saveLater")) from exc
            raise Unavailable("KMS_REJECTED", t("kms.encryptFailed", message=exc.message)) from exc


def _require_usable(info: HostInfo) -> None:
    if info.problems:
        raise Invalid(
            "INSTANCE_NOT_USABLE",
            t("instance.tokenUnusable", problems=joined(info.problems)),
            problems=info.problems,
        )


def _prefix(raw: str) -> str:
    prefix = (raw or "").strip()
    if not prefix:
        raise Invalid("PREFIX_REQUIRED", t("instance.prefixRequired"))
    return prefix


def _default_name(kind: HostKind, base_url: str) -> str:
    if kind is HostKind.GITHUB:
        return f"GitHub · {github_org(base_url)}"
    return f"{kind.label} · {urlsplit(base_url).hostname}"
