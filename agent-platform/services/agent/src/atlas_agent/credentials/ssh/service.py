"""SshKeyService（应用服务）、OwnerAccess（策略）。

    list(principal, owner)                         名下的密钥（不含私钥）
    events(principal, owner)                       操作记录（密钥删了还在）
    probe_host(endpoint)                           新建第一步：取主机公钥给用户核对，不落库
    create(principal, owner, name, endpoint, confirmed)
                                                   新建第二步：重取主机公钥比对 confirmed → 生成 →
                                                   KMS 加密 → 入库；同一主体同一主机已有一把就拒绝
    set_enabled · regenerate · reverify_host · delete
    active_materials(owner_uuid)                   只给下发领域：启用的密钥，私钥解密后包在
                                                   SecretStr 里
    purge_owner(owner_uuid, actor)                 主体被删除时：名下全部删除，操作记录保留

★ 私钥生成后立即交 KMS 加密，原文不留在行里；解密只在 active_materials 一处。
★ 第二步重取一次再比对，不信任前端传回来的主机公钥；只存用户核对过的那几把。
★ 谁能管（OwnerAccess）：人只管自己的；数字员工的，由对它所属智能体有编辑权的人管（以数字员工为
  权限的智能体编辑权是 OWNER，见 auth/agent_access.py 的 edit_level）。管理员也不能代管别人的。
  看不到的密钥一律 404，不泄露存在。
"""

from __future__ import annotations

import logging
from uuid import UUID

from atlas_kmsclient import KmsClient, KmsError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ... import kms as atlas_kms
from ...auth.agent_access import AgentAccess, edit_level
from ...auth.principal import Principal
from ...db.models import Agent, SshKey, SshKeyEvent
from ...db.session import fetch_one
from ...errors import AppError, DependencyUnavailable
from ...ids import uuid7
from .keys import HostKeyScanner, KeyPairGenerator
from .repository import SshKeyRepository
from .values import (
    CredentialOwner,
    HostKeyMismatch,
    HostKeys,
    OwnerKind,
    SshEndpoint,
    SshKeyExists,
    SshKeyNotFound,
    SshMaterial,
)

__all__ = ["OwnerAccess", "SshKeyService"]

logger = logging.getLogger(__name__)

_NAME_MAX = 64


class OwnerAccess:
    """agents：智能体的数据权限（AgentAccess）。不经接口的内部调用（下发、清理）不经过它。"""

    def __init__(self, session: AsyncSession, agents: AgentAccess) -> None:
        self._session = session
        self._agents = agents

    async def require(self, principal: Principal, owner: CredentialOwner) -> None:
        if owner.kind is OwnerKind.PERSON:
            if owner.subject_uuid != principal.uid:
                raise SshKeyNotFound("SSH 密钥不存在")
            return
        agent = await fetch_one(self._session, Agent, Agent.agent_uuid == owner.agent_uuid)
        if agent is None or agent.digital_employee_uid != owner.subject_uuid:
            raise SshKeyNotFound("SSH 密钥不存在")
        await self._agents.require(principal, agent, edit_level(agent))


def _owner_of(key: SshKey) -> CredentialOwner:
    return CredentialOwner(key.owner_uuid, OwnerKind(key.owner_kind), key.agent_uuid)


def _endpoint_of(key: SshKey) -> SshEndpoint:
    return SshEndpoint(key.host, key.port)


class SshKeyService:
    """kms 不给就用进程里那一份（kms.get_kms，测试里换成 LocalKms）。"""

    def __init__(
        self,
        session: AsyncSession,
        *,
        access: OwnerAccess | None = None,
        kms: KmsClient | None = None,
        scanner: HostKeyScanner | None = None,
        generator: KeyPairGenerator | None = None,
    ) -> None:
        self._session = session
        self._repo = SshKeyRepository(session)
        self._access = access
        self._kms = kms
        self._scanner = scanner or HostKeyScanner()
        self._generator = generator or KeyPairGenerator()

    @property
    def kms(self) -> KmsClient:
        return self._kms or atlas_kms.get_kms()

    async def _require(self, principal: Principal, owner: CredentialOwner) -> None:
        assert self._access is not None, "管理类方法要带 OwnerAccess"
        await self._access.require(principal, owner)

    async def _key(self, principal: Principal, key_uuid: UUID) -> SshKey:
        key = await self._repo.get(key_uuid, lock=True)
        if key is None:
            raise SshKeyNotFound("SSH 密钥不存在")
        await self._require(principal, _owner_of(key))
        return key

    # ------------------------------------------------------------------ 查

    async def list(self, principal: Principal, owner: CredentialOwner) -> list[SshKey]:
        await self._require(principal, owner)
        return await self._repo.of_owner(owner.subject_uuid)

    async def events(self, principal: Principal, owner: CredentialOwner) -> list[SshKeyEvent]:
        await self._require(principal, owner)
        return await self._repo.events_of(owner.subject_uuid)

    async def probe_host(self, endpoint: SshEndpoint) -> HostKeys:
        return await self._scanner.scan(endpoint)

    # ------------------------------------------------------------------ 改

    async def create(
        self,
        principal: Principal,
        owner: CredentialOwner,
        name: str,
        endpoint: SshEndpoint,
        confirmed: list[str],
    ) -> SshKey:
        await self._require(principal, owner)
        name = _checked_name(name)
        if await self._repo.at(owner.subject_uuid, endpoint) is not None:
            raise SshKeyExists(
                f"{endpoint} 已经有一把 SSH 密钥：同一台主机只能配一把"
                "（要访问多个项目，把同一把公钥加到这些项目上）"
            )
        host_keys = await self._trusted(endpoint, confirmed)
        key = SshKey(
            owner_uuid=owner.subject_uuid,
            owner_kind=owner.kind.value,
            agent_uuid=owner.agent_uuid,
            name=name,
            host=endpoint.host,
            port=endpoint.port,
            host_keys=host_keys.text(),
            enabled=True,
            version=1,
            created_by_uuid=principal.uid,
        )
        key.key_uuid = uuid7()  # 公钥注释要用编号：先定下来
        await self._rekey(key)
        self._repo.add(key)
        self._record(key, "created", principal.uid)
        try:
            await self._repo.flush()
        except IntegrityError as exc:
            raise SshKeyExists(f"{endpoint} 已经有一把 SSH 密钥") from exc
        return key

    async def set_enabled(self, principal: Principal, key_uuid: UUID, enabled: bool) -> SshKey:
        key = await self._key(principal, key_uuid)
        if key.enabled != enabled:
            key.enabled = enabled
            self._record(key, "enabled" if enabled else "disabled", principal.uid)
            await self._repo.flush()
        return key

    async def regenerate(self, principal: Principal, key_uuid: UUID) -> SshKey:
        """换一对新的，version 加 1：旧的下一轮起不再下发，用户要去 GitLab 把公钥换成新的。"""
        key = await self._key(principal, key_uuid)
        key.version += 1
        await self._rekey(key)
        self._record(key, "rekeyed", principal.uid)
        await self._repo.flush()
        return key

    async def reverify_host(
        self, principal: Principal, key_uuid: UUID, confirmed: list[str]
    ) -> SshKey:
        """主机公钥变了（GitLab 重装、换了机器）时：重取、比对用户确认的指纹，换掉记下的。"""
        key = await self._key(principal, key_uuid)
        key.host_keys = (await self._trusted(_endpoint_of(key), confirmed)).text()
        self._record(key, "host_trusted", principal.uid)
        await self._repo.flush()
        return key

    async def delete(self, principal: Principal, key_uuid: UUID) -> None:
        key = await self._key(principal, key_uuid)
        self._record(key, "deleted", principal.uid)
        await self._repo.remove(key)
        await self._repo.flush()

    async def purge_owner(self, owner_uuid: UUID, actor: UUID) -> int:
        """主体被删除（智能体归档）：名下全部删掉，每把记一条 deleted。"""
        keys = await self._repo.of_owner(owner_uuid)
        for key in keys:
            self._record(key, "deleted", actor)
            await self._repo.remove(key)
        await self._repo.flush()
        return len(keys)

    # ------------------------------------------------------------------ 下发

    async def active_materials(self, owner_uuid: UUID) -> list[SshMaterial]:
        """这个主体启用的密钥，私钥解密后交出。

        ★ 解不开的（KMS 不可用且没有缓存、版本被停用）跳过并记日志：这一轮照常，只是少这一把，
          用它连 GitLab 会被拒；不为一把钥匙让整轮失败。
        """
        out: list[SshMaterial] = []
        for key in await self._repo.enabled_of(owner_uuid):
            try:
                private = await self.kms.decrypt(key.sealed_private)
            except KmsError as exc:
                logger.warning("SSH 密钥 %s 解不开，这一轮不下发：%s", key.key_uuid, exc)
                continue
            out.append(
                SshMaterial(
                    key_uuid=key.key_uuid,
                    version=key.version,
                    endpoint=_endpoint_of(key),
                    host_keys=HostKeys.from_text(key.host_keys),
                    private=private,
                )
            )
        return out

    # ------------------------------------------------------------------ 内部

    async def _trusted(self, endpoint: SshEndpoint, confirmed: list[str]) -> HostKeys:
        """重取一次主机公钥：用户确认过的指纹都在才算数，只留确认过的那几把。"""
        if not confirmed:
            raise HostKeyMismatch("要先核对主机公钥的指纹")
        scanned = await self._scanner.scan(endpoint)
        if not scanned.matches(confirmed):
            raise HostKeyMismatch(
                f"{endpoint} 现在给出的主机公钥和你核对的指纹不一致：可能有人冒充这台主机，"
                "也可能它刚换了钥匙。请重新取一次、和 GitLab 管理员核对后再确认"
            )
        return scanned.only(confirmed)

    async def _rekey(self, key: SshKey) -> None:
        """生成一对新的、私钥交 KMS 加密。公钥注释 atlas-<编号前 8 位>：GitLab 上一眼看出是哪把。"""
        pair = self._generator.generate(f"atlas-{key.key_uuid.hex[:8]}")
        try:
            sealed = await self.kms.encrypt(atlas_kms.SSH_KEY, pair.private)
        except KmsError as exc:
            logger.warning("SSH 私钥加密失败：%s", exc)
            raise DependencyUnavailable("密钥服务暂时不可用，没有生成成功，请稍后再试") from exc
        key.public_key = pair.public_key
        key.fingerprint = pair.fingerprint
        key.sealed_private = sealed

    def _record(self, key: SshKey, kind: str, actor: UUID) -> None:
        self._repo.record(
            SshKeyEvent(
                key_uuid=key.key_uuid,
                owner_uuid=key.owner_uuid,
                kind=kind,
                fingerprint=key.fingerprint,
                key_name=key.name,
                endpoint=str(_endpoint_of(key)),
                actor_uuid=actor,
            )
        )


class InvalidName(AppError):
    status_code = 400
    kind = "invalid_ssh_key_name"


def _checked_name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > _NAME_MAX:
        raise InvalidName(f"名称要填，最多 {_NAME_MAX} 个字")
    return name
