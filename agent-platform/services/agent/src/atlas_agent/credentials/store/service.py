"""CredentialService：凭据库的唯一入口。

    list(principal, owner)            一个主体的凭据（共享的人人能看）
    get(principal, uuid)              一条（看得到才给）
    add(principal, owner, kind, input)  新建：判权 → 网站领域解析网站 → 类型领域校验、算槽 →
                                      记住 SSH 主机 → 查占槽 → KMS 加密 → 入库（凭据、槽、事件
                                      一个事务）
    update · set_enabled · rotate · remove
    set_use_shared(principal, owner, on)  数字员工的「使用共享凭据」
    open(rows)                        只给下发领域：解密后包在 SecretStr 里；解不开的跳过并记日志
    purge_owner(owner)                主体没了（归档智能体）：全部删掉，逐条发 CredentialRemoved

★ 原文交 KMS 加密后才入库，明文不落库；解密只在 open 一处。
★ 删除、换新发领域事件（CredentialEvents），代码仓库账号领域据此去 coderepo 删旧公钥、登记新的；
  凭据库不认识 coderepo。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from uuid import UUID

from atlas_kmsclient import KmsClient, KmsError
from pydantic import SecretStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ... import kms as atlas_kms
from ...auth.principal import Principal
from ...db.models import Credential, CredentialEvent, CredentialOwnerSetting
from ...errors import Conflict, DependencyUnavailable
from ...ids import uuid7
from ..kinds import CredentialKind, CredentialKinds, Current, Draft, InvalidCredential, Validated
from ..sites.service import SiteCatalog
from ..sites.values import Site, SiteRef
from .access import OwnerAccess
from .repository import CredentialRepository
from .values import (
    CredentialEvents,
    CredentialInput,
    CredentialNotFound,
    CredentialOwner,
    CredentialRemoved,
    CredentialRotated,
    OpenCredential,
    OwnerKind,
    SlotTaken,
)

__all__ = ["KIND_LABEL", "CredentialService", "stored_sites"]

logger = logging.getLogger(__name__)


def stored_sites(row: Credential) -> tuple[SiteRef, ...]:
    """凭据上记的网站：库里每项是 {source, ref}（迁移 0057 之前是拼了前缀的字符串）。"""
    return tuple(SiteRef.from_json(x) for x in row.sites or ())


KIND_LABEL = {
    "ssh": "SSH 密钥",
    "token": "令牌",
    "password": "账号密码",
    "env": "环境变量",
    "file": "文件",
}


class CredentialService:
    """access：管理类方法要；内部调用（下发、清理）不给。sites：解析网站、记住主机（管理类方法要）。
    kms 不给就用进程里那一份（kms.get_kms，测试里换成 LocalKms）。"""

    def __init__(
        self,
        session: AsyncSession,
        *,
        access: OwnerAccess | None = None,
        sites: SiteCatalog | None = None,
        kinds: CredentialKinds | None = None,
        kms: KmsClient | None = None,
        events: CredentialEvents | None = None,
    ) -> None:
        self._session = session
        self._repo = CredentialRepository(session)
        self._access = access
        self._sites = sites
        self._kinds = kinds or CredentialKinds()
        self._kms = kms
        self._events = events

    def subscribe(self, events: CredentialEvents) -> None:
        """装配时接上领域事件的订阅方（代码仓库账号领域）。"""
        self._events = events

    @property
    def kms(self) -> KmsClient:
        return self._kms or atlas_kms.get_kms()

    @property
    def repo(self) -> CredentialRepository:
        return self._repo

    @property
    def sites(self) -> SiteCatalog:
        assert self._sites is not None, "管理类方法要带 SiteCatalog"
        return self._sites

    async def require(
        self, principal: Principal, owner: CredentialOwner, *, manage: bool = True
    ) -> None:
        assert self._access is not None, "管理类方法要带 OwnerAccess"
        await self._access.require(principal, owner, manage=manage)

    async def _row(self, principal: Principal, credential_uuid: UUID, *, lock: bool) -> Credential:
        row = await self._repo.get(credential_uuid, lock=lock)
        if row is None:
            raise CredentialNotFound("凭据不存在")
        await self.require(principal, CredentialOwner.of_row(row))
        return row

    # ------------------------------------------------------------------ 查

    async def list(self, principal: Principal, owner: CredentialOwner) -> list[Credential]:
        await self.require(principal, owner, manage=False)
        return await self._repo.of_owner(owner)

    async def get(self, principal: Principal, credential_uuid: UUID) -> Credential:
        """不锁行：给只读、登记这类不改凭据本身的操作用。"""
        return await self._row(principal, credential_uuid, lock=False)

    async def slots(self, rows: Sequence[Credential]) -> dict[UUID, list[str]]:
        return await self._repo.slots_of(r.credential_uuid for r in rows)

    async def use_shared(self, owner: CredentialOwner) -> bool:
        return await self._repo.use_shared(owner)

    async def use_shared_of(self, owners: Sequence[CredentialOwner]) -> dict[CredentialOwner, bool]:
        return await self._repo.use_shared_of(owners)

    # ------------------------------------------------------------------ 改

    async def add(
        self,
        principal: Principal,
        owner: CredentialOwner,
        kind: CredentialKind,
        data: CredentialInput,
    ) -> Credential:
        await self.require(principal, owner)
        sites = await self._resolve(kind, data.sites, required=True)
        if data.generate:
            if kind is not CredentialKind.SSH:
                raise InvalidCredential("只有 SSH 密钥能由平台生成")
            assert sites is not None
            validated = self._kinds.generate_ssh(
                sites, f"Atlas · {principal.name or '我'}", name=data.name
            )
        else:
            validated = self._kinds.validate(kind, self._draft(data, sites))
        return await self._insert(owner, kind, validated, sites, actor=principal.uid)

    async def add_generated_ssh(
        self,
        owner: CredentialOwner,
        sites: tuple[Site, ...],
        *,
        name: str,
        comment: str,
        actor: UUID,
        repo: bool = False,
    ) -> Credential:
        """为数字员工建代码仓库账号时一起生成的那把（调用方已判过权）。repo：页面标「代码仓库」。"""
        validated = self._kinds.generate_ssh(sites, comment, name=name)
        if repo:
            validated.public["repo"] = True
        return await self._insert(owner, CredentialKind.SSH, validated, sites, actor=actor)

    async def _insert(
        self,
        owner: CredentialOwner,
        kind: CredentialKind,
        v: Validated,
        sites: tuple[Site, ...] | None,
        *,
        actor: UUID,
    ) -> Credential:
        slots = [s.text for s in v.slots or ()]
        await self._check_slots(owner, slots, None)
        if kind is CredentialKind.SSH and sites:
            await self.sites.ensure_trusted(sites)
        row = Credential(
            credential_uuid=uuid7(),
            owner_kind=owner.kind.value,
            owner_uuid=owner.uuid,
            agent_uuid=owner.agent_uuid,
            kind=kind.value,
            name=v.name,
            sites=[ref.to_json() for ref in v.sites or ()],
            public=dict(v.public),
            sealed=await self._seal(v.secret) if v.secret is not None else None,
            enabled=True,
            version=1,
            created_by_uuid=actor,
        )
        self._repo.add(row)
        await self._repo.replace_slots(row, slots)
        self._record(row, "created", actor)
        try:
            await self._repo.flush()
        except IntegrityError as exc:
            raise SlotTaken("同一个位置刚被另一条凭据占了，请刷新后再试") from exc
        return row

    async def update(
        self, principal: Principal, credential_uuid: UUID, data: CredentialInput
    ) -> Credential:
        row = await self._row(principal, credential_uuid, lock=True)
        kind = CredentialKind(row.kind)
        sites = await self._resolve(kind, data.sites, required=False)
        current = Current(
            name=row.name,
            public=dict(row.public or {}),
            sites=stored_sites(row),
            has_secret=row.sealed is not None,
        )
        v = self._kinds.validate(kind, self._draft(data, sites), current)
        owner = CredentialOwner.of_row(row)
        if v.slots is not None:
            slots = [s.text for s in v.slots]
            await self._check_slots(owner, slots, row.credential_uuid)
            if kind is CredentialKind.SSH and sites:
                await self.sites.ensure_trusted(sites)
            await self._repo.replace_slots(row, slots)
        if v.sites is not None:
            row.sites = [ref.to_json() for ref in v.sites]
        row.name = v.name
        row.public = {**(row.public or {}), **v.public}
        if v.secret is not None:
            row.sealed = await self._seal(v.secret)
            row.version += 1
        elif v.clear_secret and row.sealed is not None:
            row.sealed = None
            row.version += 1
        self._record(row, "updated", principal.uid)
        try:
            await self._repo.flush()
        except IntegrityError as exc:
            raise SlotTaken("同一个位置刚被另一条凭据占了，请刷新后再试") from exc
        return row

    async def set_enabled(
        self, principal: Principal, credential_uuid: UUID, on: bool
    ) -> Credential:
        row = await self._row(principal, credential_uuid, lock=True)
        if row.enabled != on:
            row.enabled = on
            self._record(row, "enabled" if on else "disabled", principal.uid)
            await self._repo.flush()
        return row

    async def rotate(self, principal: Principal, credential_uuid: UUID) -> Credential:
        """平台生成的 SSH 密钥换一对新的（version 加 1）：旧的下一轮起不再下发。"""
        row = await self._row(principal, credential_uuid, lock=True)
        public = dict(row.public or {})
        if row.kind != CredentialKind.SSH or public.get("source") != "generate":
            raise Conflict("只有平台生成的 SSH 密钥能更换")
        key = self._kinds.generate_ssh((), str(public.get("comment") or f"Atlas · {row.name}"))
        assert key.secret is not None
        row.sealed = await self._seal(key.secret)
        row.public = {**public, **{k: key.public[k] for k in ("fingerprint", "public_key")}}
        row.version += 1
        self._record(row, "rotated", principal.uid)
        await self._repo.flush()
        if self._events is not None:
            await self._events.rotated(
                CredentialRotated(
                    row.credential_uuid,
                    CredentialOwner.of_row(row),
                    row.version,
                    row.name,
                    str(row.public["public_key"]),
                ),
                principal.uid,
            )
        return row

    async def remove(self, principal: Principal, credential_uuid: UUID) -> None:
        row = await self._row(principal, credential_uuid, lock=True)
        await self._delete([row], principal.uid)

    async def set_use_shared(self, principal: Principal, owner: CredentialOwner, on: bool) -> bool:
        """只有数字员工有这个开关：人的智能体总是能用共享凭据。"""
        if owner.kind is not OwnerKind.AGENT:
            raise Conflict("只有数字员工能关掉共享凭据")
        await self.require(principal, owner)
        row = await self._repo.setting(owner, lock=True)
        if row is None:
            row = CredentialOwnerSetting(owner_kind=owner.kind.value, owner_uuid=owner.uuid)
            self._repo.add(row)
        row.use_shared = on
        await self._repo.flush()
        return on

    async def purge_owner(self, owner: CredentialOwner, actor: UUID | None = None) -> int:
        """主体没了（智能体归档）：名下全部删掉，每条记一个 deleted、发 CredentialRemoved。"""
        rows = await self._repo.of_owner(owner)
        await self._delete(rows, actor)
        await self._repo.remove_setting(owner)
        await self._repo.flush()
        return len(rows)

    async def _delete(self, rows: Sequence[Credential], actor: UUID | None) -> None:
        for row in rows:
            self._record(row, "deleted", actor)
        removed = [
            CredentialRemoved(r.credential_uuid, CredentialOwner.of_row(r), r.kind, r.version)
            for r in rows
        ]
        await self._repo.remove(rows)
        await self._repo.flush()
        if self._events is not None:
            for event in removed:  # 逐个：领域事件，一条凭据一个；订阅方去各个代码仓库删公钥
                await self._events.removed(event, actor)

    # ------------------------------------------------------------------ 下发

    async def open(self, rows: Sequence[Credential]) -> list[OpenCredential]:
        """解密这几条交出，一次请求解完。

        ★ 解不开的（KMS 不可用且没有缓存、版本被停用）跳过并记日志：这一轮照常，只是少这一条；
          不为一条凭据让整轮失败。
        """
        secrets = await self.kms.decrypt_many([row.sealed for row in rows if row.sealed])
        out: list[OpenCredential] = []
        for row in rows:
            secret = secrets[row.sealed] if row.sealed else None
            if isinstance(secret, KmsError):
                logger.warning("凭据 %s 解不开，这一轮不下发：%s", row.credential_uuid, secret)
                continue
            out.append(
                OpenCredential(
                    credential_uuid=row.credential_uuid,
                    kind=row.kind,
                    name=row.name,
                    version=row.version,
                    public=dict(row.public or {}),
                    secret=secret,
                )
            )
        return out

    # ------------------------------------------------------------------ 内部

    async def _resolve(
        self, kind: CredentialKind, refs: tuple[SiteRef, ...] | None, *, required: bool
    ) -> tuple[Site, ...] | None:
        if kind in (CredentialKind.ENV, CredentialKind.FILE):
            return ()
        if refs is None:
            if required:
                raise InvalidCredential("至少选一个网站")
            return None
        return await self.sites.resolve(refs)

    @staticmethod
    def _draft(data: CredentialInput, sites: tuple[Site, ...] | None) -> Draft:
        return Draft(
            name=data.name,
            sites=sites,
            secret=data.secret,
            passphrase=data.passphrase,
            username=data.username,
            how=data.how,
            header=data.header,
            secret_flag=data.secret_flag,
            note=data.note,
        )

    async def _check_slots(
        self, owner: CredentialOwner, slots: Sequence[str], own: UUID | None
    ) -> None:
        """占槽冲突当场拒，并说出被谁占了。"""
        holders = {s: u for s, u in (await self._repo.holders(owner, slots)).items() if u != own}
        if not holders:
            return
        slot, holder = next(iter(holders.items()))
        other = await self._repo.get(holder)
        what = slot.split(":", 1)[1] if ":" in slot else slot
        raise SlotTaken(
            f"{what} 已在用「{other.name if other else '另一条凭据'}」：同一个位置只能有一条",
            slot=slot,
        )

    async def _seal(self, secret: SecretStr) -> str:
        try:
            return await self.kms.encrypt(atlas_kms.CREDENTIAL_KEY, secret)
        except KmsError as exc:
            logger.warning("凭据加密失败：%s", exc)
            raise DependencyUnavailable("密钥服务暂时不可用，没有保存成功，请稍后再试") from exc

    def _record(self, row: Credential, kind: str, actor: UUID | None) -> None:
        public = row.public or {}
        clue = public.get("fingerprint") or (
            f"…{public['tail']}" if public.get("tail") else public.get("username") or ""
        )
        summary = " · ".join(x for x in (row.name, KIND_LABEL.get(row.kind, row.kind), clue) if x)
        self._repo.record(
            CredentialEvent(
                credential_uuid=row.credential_uuid,
                owner_kind=row.owner_kind,
                owner_uuid=row.owner_uuid,
                kind=kind,
                summary=summary[:256],
                actor_uuid=actor,
            )
        )
