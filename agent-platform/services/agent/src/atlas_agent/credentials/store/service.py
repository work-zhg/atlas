from __future__ import annotations

import builtins
import logging
from collections.abc import Sequence
from uuid import UUID

from atlas_base import localize, uuid7
from atlas_kmsclient import KmsClient, KmsError
from pydantic import SecretStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ... import kms as atlas_kms
from ...auth.principal import Principal
from ...db.models import Credential, CredentialEvent, OwnerSetting
from ...errors import Conflict, DependencyUnavailable
from ...i18n import t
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
    return tuple(SiteRef.from_json(x) for x in row.sites or ())


KIND_LABEL = {
    "ssh": t("credential.sshKey"),
    "token": t("credential.token"),
    "password": t("credential.login"),
    "env": t("credential.variable"),
    "file": t("bot.file"),
}


class CredentialService:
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
            raise CredentialNotFound(t("credential.missing"))
        await self.require(principal, CredentialOwner.of_row(row))
        return row

    async def list(self, principal: Principal, owner: CredentialOwner) -> list[Credential]:
        await self.require(principal, owner, manage=False)
        return await self._repo.of_owner(owner)

    async def get(self, principal: Principal, credential_uuid: UUID) -> Credential:
        return await self._row(principal, credential_uuid, lock=False)

    async def slots(self, rows: Sequence[Credential]) -> dict[UUID, builtins.list[str]]:
        return await self._repo.slots_of(r.credential_uuid for r in rows)

    async def use_shared(self, owner: CredentialOwner) -> bool:
        return await self._repo.use_shared(owner)

    async def use_shared_of(self, owners: Sequence[CredentialOwner]) -> dict[CredentialOwner, bool]:
        return await self._repo.use_shared_of(owners)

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
                raise InvalidCredential(t("credential.generateSshOnly"))
            assert sites is not None
            validated = self._kinds.generate_ssh(
                sites, f"Atlas · {principal.name or localize(t('credential.me'))}", name=data.name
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
            raise SlotTaken(t("credential.slotJustTaken")) from exc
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
            row.replace_secret(await self._seal(v.secret))
        elif v.clear_secret and row.sealed is not None:
            row.replace_secret(None)
        self._record(row, "updated", principal.uid)
        try:
            await self._repo.flush()
        except IntegrityError as exc:
            raise SlotTaken(t("credential.slotJustTaken")) from exc
        return row

    async def set_enabled(
        self, principal: Principal, credential_uuid: UUID, on: bool
    ) -> Credential:
        row = await self._row(principal, credential_uuid, lock=True)
        if row.enabled != on:
            row.enable() if on else row.disable()
            self._record(row, "enabled" if on else "disabled", principal.uid)
            await self._repo.flush()
        return row

    async def rotate(self, principal: Principal, credential_uuid: UUID) -> Credential:
        row = await self._row(principal, credential_uuid, lock=True)
        public = dict(row.public or {})
        if row.kind != CredentialKind.SSH or public.get("source") != "generate":
            raise Conflict(t("credential.replaceGenerated"))
        key = self._kinds.generate_ssh((), str(public.get("comment") or f"Atlas · {row.name}"))
        assert key.secret is not None
        row.replace_secret(
            await self._seal(key.secret),
            {**public, **{k: key.public[k] for k in ("fingerprint", "public_key")}},
        )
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
        if owner.kind is not OwnerKind.AGENT:
            raise Conflict(t("credential.optOutDigitalOnly"))
        await self.require(principal, owner)
        row = await self._repo.setting(owner, lock=True)
        if row is None:
            row = OwnerSetting(owner_kind=owner.kind.value, owner_uuid=owner.uuid)
            self._repo.add(row)
        row.use_shared = on
        await self._repo.flush()
        return on

    async def purge_owner(self, owner: CredentialOwner, actor: UUID | None = None) -> int:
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

    async def open(self, rows: Sequence[Credential]) -> builtins.list[OpenCredential]:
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

    async def _resolve(
        self, kind: CredentialKind, refs: tuple[SiteRef, ...] | None, *, required: bool
    ) -> tuple[Site, ...] | None:
        if kind in (CredentialKind.ENV, CredentialKind.FILE):
            return ()
        if refs is None:
            if required:
                raise InvalidCredential(t("credential.siteRequired"))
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
        holders = {s: u for s, u in (await self._repo.holders(owner, slots)).items() if u != own}
        if not holders:
            return
        slot, holder = next(iter(holders.items()))
        other = await self._repo.get(holder)
        what = slot.split(":", 1)[1] if ":" in slot else slot
        raise SlotTaken(
            t("credential.slotTakenBy", what=what, name=other.name)
            if other
            else t("credential.slotTaken", what=what),
            slot=slot,
        )

    async def _seal(self, secret: SecretStr) -> str:
        try:
            return await self.kms.encrypt(atlas_kms.CREDENTIAL_KEY, secret)
        except KmsError as exc:
            logger.warning("凭据加密失败：%s", exc)
            raise DependencyUnavailable(t("credential.kmsDown")) from exc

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
