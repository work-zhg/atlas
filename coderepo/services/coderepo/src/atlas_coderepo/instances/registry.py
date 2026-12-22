"""InstanceRegistry：实例的唯一入口（c4-model/coderepo/code-instances.html）。

    接入        先测试连接（令牌有效、持有人是管理员、带 api 和 sudo；GitHub：App 权限齐全），
               凭据交 KMS 加密后存；库里关于这台实例只多一行 cr_instance，没有首次同步
    改设置      名称、新账号规则
    换令牌      先测试再存，连接状态回到正常
    断开        发 InstanceDisconnected（账号领域删本实例的对应关系），删本行；实例上的东西一样不动
    取适配器    别的领域都从这里拿 CodeHost；实例连接失败时写操作直接拒

★ 不依赖别的领域：断开时谁要跟着删，由组合根订阅事件。
★ 在用户中心登记「代码仓库实例」数据对象由入口做（那是身份与权限的事）。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID

from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Conflict, Invalid, NotFound, Unavailable
from .adapters import github_org
from .factory import HostFactory
from .host import CodeHost, HostInfo
from .kinds import HostKind, HumanUsernameRule
from .model import Health, Instance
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
    """断开实例后发出：账号领域删本实例的对应关系；实例上的东西一样不动。"""

    instance_uuid: UUID
    tenant_uuid: UUID


DisconnectHandler = Callable[[AsyncSession, InstanceDisconnected], Awaitable[None]]


@dataclass(frozen=True)
class ConnectSpec:
    kind: HostKind
    base_url: str
    #: GitLab、Gitea：管理员令牌；GitHub：App 私钥（PEM）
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
        raise Invalid("BAD_URL", "实例地址要以 http:// 或 https:// 开头")
    if kind is HostKind.GITLAB and parts.hostname == "gitlab.com":
        raise Invalid(
            "GITLAB_COM_UNSUPPORTED",
            "只接自建 GitLab：GitLab.com 不能用接口建用户，群组令牌也不能给用户加公钥",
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

    # ── 读

    async def list(self) -> list[Instance]:
        return await self.repo.list()

    async def get(self, instance_uuid: UUID) -> Instance:
        inst = await self.repo.get(instance_uuid)
        if inst is None:
            raise NotFound("INSTANCE_NOT_FOUND", "没有这个实例")
        return inst

    async def host(self, instance: Instance, *, write: bool = False) -> CodeHost:
        """取适配器。write=True：实例连接失败时直接拒，不去试。"""
        if write and not instance.writable():
            raise Conflict(
                "INSTANCE_NOT_WRITABLE",
                f"{instance.name} 连接失败（{instance.health_reason or instance.health}），"
                "暂时不能操作",
                health=instance.health,
            )
        return await self._factory.build(instance)

    # ── 测试连接

    async def test_spec(self, spec: ConnectSpec) -> HostInfo:
        base_url = normalize_url(spec.kind, spec.base_url)
        if not spec.secret.strip():
            raise Invalid("SECRET_REQUIRED", "要填管理员令牌（GitHub 是 App 私钥）")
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

    # ── 写

    async def connect(self, spec: ConnectSpec, actor_uid: str) -> Instance:
        base_url = normalize_url(spec.kind, spec.base_url)
        spec = replace(spec, base_url=base_url, secret=spec.secret.strip())
        if spec.kind is not HostKind.GITHUB and not spec.agent_mail_domain.strip():
            raise Invalid(
                "MAIL_DOMAIN_REQUIRED", "要填数字员工的邮箱域名（如 noreply.company.com）"
            )
        if await self.repo.by_url(base_url) is not None:
            raise Conflict("INSTANCE_EXISTS", f"{base_url} 已经接入过了")
        # 再测一次（两次请求之间令牌可能变了）
        info = await self.test_spec(spec)
        _require_usable(info)
        inst = Instance(
            kind=spec.kind.value,
            name=(spec.name or "").strip() or _default_name(spec.kind, base_url),
            base_url=base_url,
            ssh_endpoint=info.ssh_endpoint,
            credential_kms=await self._seal(spec.secret),
            credential_hint=_hint(spec, info),
            credential_expires_at=_expires(info),
            github_app_id=spec.github_app_id,
            github_installation_id=spec.github_installation_id,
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
                raise Invalid("NAME_REQUIRED", "名称不能为空")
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
        instance.credential_kms = await self._seal(spec.secret)
        instance.credential_hint = _hint(spec, info)
        instance.credential_expires_at = _expires(info)
        instance.github_installation_id = spec.github_installation_id
        instance.ssh_endpoint = info.ssh_endpoint or instance.ssh_endpoint
        instance.health = Health.OK.value
        instance.health_reason = None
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

    async def _seal(self, secret: str) -> str:
        try:
            return await self._kms.encrypt(self._kms_key, secret)
        except KmsError as exc:
            if exc.kind is KmsErrorKind.UNAVAILABLE:
                raise Unavailable("KMS_UNAVAILABLE", "密钥管理服务暂时连不上，稍后再保存") from exc
            raise Unavailable("KMS_REJECTED", f"密钥管理服务没能加密：{exc.message}") from exc


def _require_usable(info: HostInfo) -> None:
    if info.problems:
        raise Invalid(
            "INSTANCE_NOT_USABLE",
            "这个令牌接不进来：" + "；".join(info.problems),
            problems=info.problems,
        )


def _hint(spec: ConnectSpec, info: HostInfo) -> str:
    if spec.kind is HostKind.GITHUB:
        return f"{info.holder} · 安装 {spec.github_installation_id}"
    return f"{info.holder} ••••{spec.secret[-4:]}"


def _expires(info: HostInfo) -> datetime | None:
    if info.expires_at is None:
        return None
    return datetime(info.expires_at.year, info.expires_at.month, info.expires_at.day, tzinfo=UTC)


def _prefix(raw: str) -> str:
    prefix = (raw or "").strip()
    if not prefix:
        raise Invalid("PREFIX_REQUIRED", "数字员工的用户名前缀不能为空（如 atlas-）")
    return prefix


def _default_name(kind: HostKind, base_url: str) -> str:
    if kind is HostKind.GITHUB:
        return f"GitHub · {github_org(base_url)}"
    return f"{kind.title} · {urlsplit(base_url).hostname}"
