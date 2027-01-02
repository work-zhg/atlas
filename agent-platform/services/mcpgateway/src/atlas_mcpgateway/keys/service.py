from __future__ import annotations

import logging
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.authorization import Authorization
from ..audit import AuditLog
from ..db.models import ApiKey
from ..errors import Conflict, Invalid, NotFound, Unavailable
from ..i18n import t
from ..kms import CLIENT_KEY, seal
from .owner import AGENT, KeyOwner
from .repository import ApiKeyRepository
from .secret import KeySecret

logger = logging.getLogger(__name__)

__all__ = ["ApiKeys", "Bound"]


@dataclass(frozen=True)
class Bound:
    bound: int
    without_key: tuple[str, ...] = ()
    bound_to_other: tuple[str, ...] = ()


class ApiKeys:
    def __init__(
        self, session: AsyncSession, authz: Authorization, kms: KmsClient | None = None
    ) -> None:
        self.session = session
        self._repo = ApiKeyRepository(session)
        self._authz = authz
        self._kms = kms

    async def get(self, uuid: UUID) -> ApiKey:
        row = await self._repo.get(uuid)
        if row is None:
            raise NotFound(t("key.missing"), key=str(uuid))
        return row

    async def user_key(self, uid: UUID) -> ApiKey | None:
        return await self._repo.owned_by(KeyOwner.user(uid))

    async def client_key(self, client_type: str, client_code: str) -> ApiKey | None:
        if not client_code.strip():
            return None
        return await self._repo.owned_by(KeyOwner.client(client_type, client_code))

    async def authenticate(self, secret: str) -> ApiKey | None:
        return await self._repo.authenticate(KeySecret(secret).digest)

    async def reveal(self, key: ApiKey) -> str | None:
        if key.key_type != "client":
            return None
        if key.secret_kms:
            try:
                return (await self._need_kms().decrypt(key.secret_kms)).get_secret_value()
            except KmsError as exc:
                if exc.kind is KmsErrorKind.UNAVAILABLE:
                    raise Unavailable(t("kms.unavailable"), code="KMS_UNAVAILABLE") from exc
                logger.error("智能体 Key %s 的原文解不开：%s", key.uuid, exc)
                return None
        return key.secret

    async def page(
        self,
        *,
        status: str | None = None,
        q: str | None = None,
        mine: UUID | None = None,
        limit: int,
        offset: int = 0,
    ) -> tuple[Sequence[ApiKey], int]:
        return await self._repo.page(status=status, q=q, mine=mine, limit=limit, offset=offset)

    async def by_ids(self, uuids: Collection[UUID]) -> dict[UUID, ApiKey]:
        return {k.uuid: k for k in await self._repo.by_ids(uuids)}

    async def apply(self, uid: UUID, *, actor: str) -> tuple[ApiKey, str]:
        found = await self.user_key(uid)
        if found is not None and found.issued:
            raise Conflict(t("key.alreadyHave"))
        info = await self._authz.person(str(uid))
        if info is None or info.get("status") != "active":
            raise Invalid(t("key.youMissing"))
        if info.get("user_type") == "digital":
            raise Invalid(t("key.digitalEmployee"))
        if found is None:
            found = ApiKey.of(KeyOwner.user(uid), info["name"])
            return found, await self._create(found, actor=actor)
        secret = await self._issue(found)
        found.created_by = actor
        self._audit_created(found, actor)
        return found, secret

    async def reserve(self, uids: Collection[UUID], *, actor: str) -> dict[UUID, ApiKey]:
        found = await self._repo.of_users(uids)
        missing = [uid for uid in uids if uid not in found]
        people = await self._authz.people([str(uid) for uid in missing])
        for uid in missing:
            person = people.get(str(uid))
            if person is None:
                raise Invalid(t("member.missing"))
            if person["status"] != "active":
                raise Invalid(t("member.inactive", name=person["name"]))
            if person["user_type"] == "digital":
                raise Invalid(t("member.mustBePerson", name=person["name"]))
        added = [(uid, people[str(uid)]["name"]) for uid in missing]
        return found | await self._hold_places(added, actor=actor)

    async def _hold_places(
        self, people: list[tuple[UUID, str]], *, actor: str
    ) -> dict[UUID, ApiKey]:
        places = {uid: ApiKey.of(KeyOwner.user(uid), name) for uid, name in people}
        for place in places.values():
            place.created_by = actor
        try:
            await self._repo.add_all(list(places.values()))
        except IntegrityError:
            held = await self._repo.of_users(list(places))
            if not held:
                raise
            rest = [(uid, name) for uid, name in people if uid not in held]
            return held | await self._hold_places(rest, actor=actor)
        return places

    async def find_agents(self, q: str, *, limit: int) -> Sequence[ApiKey]:
        return await self._repo.find_clients(AGENT, q, limit=limit)

    async def of_agents(
        self, wanted: Mapping[str, tuple[str, UUID | None]], *, actor: str, may_create: bool
    ) -> dict[str, ApiKey]:
        found = {str(k.client_code): k for k in await self._repo.clients(AGENT, list(wanted))}
        # 逐个：建智能体时就有 Key 了，只补当时没有建成的
        for code, (name, holder) in wanted.items():
            if code in found:
                continue
            if holder is None or not may_create:
                raise Invalid(t("member.agentWithoutKey", name=name or code))
            found[code], _ = await self.ensure_client(
                client_type=AGENT, client_code=code, name=name, holder=holder, actor=actor
            )
        return found

    async def ensure_client(
        self, *, client_type: str, client_code: str, name: str, holder: UUID | None, actor: str
    ) -> tuple[ApiKey, bool]:
        whose = KeyOwner.client(client_type, client_code)
        found = await self._repo.owned_by(whose)
        if found is not None:
            if name and name != found.name:
                found.name = name[:200]
            self._bind(found, holder, actor=actor)
            return found, False
        if holder is None:
            raise Invalid(t("key.holderRequired"))
        await self._require_digital(holder)
        key = ApiKey.of(whose, name or whose.client_code or "")
        key.bind(holder)
        try:
            await self._create(key, actor=actor, nested=True)
        except IntegrityError:
            found = await self._repo.owned_by(whose)
            if found is None:
                raise
            self._bind(found, holder, actor=actor)
            return found, False
        return key, True

    async def _require_digital(self, holder: UUID) -> None:
        info = await self._authz.person(str(holder))
        if info is None or info.get("status") != "active":
            raise Invalid(t("key.holderUnknown"))
        if info.get("user_type") != "digital":
            raise Invalid(t("key.holderNotDigital"))

    def _bind(self, key: ApiKey, holder: UUID | None, *, actor: str) -> None:
        if holder is None or key.holder == holder:
            return
        key.bind(holder)
        AuditLog.record(
            self.session, actor=actor, action="key.bind", target=key.target, holder=str(holder)
        )

    async def bind_clients(
        self, client_type: str, holders: Mapping[str, UUID], *, actor: str
    ) -> Bound:
        keys = {str(k.client_code): k for k in await self._repo.clients(client_type, holders)}
        other = [code for code, k in keys.items() if k.holder not in (None, holders[code])]
        for code, key in keys.items():
            if code not in other:
                self._bind(key, holders[code], actor=actor)
        return Bound(
            bound=len(keys) - len(other),
            without_key=tuple(sorted(c for c in holders if c not in keys)),
            bound_to_other=tuple(sorted(other)),
        )

    async def _create(self, key: ApiKey, *, actor: str, nested: bool = False) -> str:
        secret = await self._issue(key)
        key.status, key.created_by = "active", actor
        await self._repo.add(key, nested=nested)
        self._audit_created(key, actor)
        return secret

    def _audit_created(self, key: ApiKey, actor: str) -> None:
        AuditLog.record(
            self.session,
            actor=actor,
            action="key.create",
            target=key.target,
            holder=str(key.holder),
        )

    async def _issue(self, key: ApiKey) -> str:
        secret = key.rotate()
        if key.key_type == "client":
            key.secret_kms = await seal(self._need_kms(), CLIENT_KEY, secret)
        return secret

    def _need_kms(self) -> KmsClient:
        if self._kms is None:
            raise RuntimeError("ApiKeys 没有给 KMS：申请、重置、取原文要用")
        return self._kms

    async def reset(self, key: ApiKey, *, actor: str) -> str:
        secret = await self._issue(key)
        AuditLog.record(self.session, actor=actor, action="key.reset", target=key.target)
        return secret

    async def block(self, key: ApiKey, *, actor: str) -> None:
        key.block()
        AuditLog.record(self.session, actor=actor, action="key.block", target=key.target)

    async def unblock(self, key: ApiKey, *, actor: str) -> None:
        key.unblock()
        AuditLog.record(self.session, actor=actor, action="key.unblock", target=key.target)

    async def rename(self, key: ApiKey, name: str) -> None:
        key.name = (name or key.client_code or key.name)[:200]

    async def delete(self, key: ApiKey, *, actor: str) -> None:
        await self._authz.forget_key(key)
        AuditLog.record(self.session, actor=actor, action="key.delete", target=key.target)
        await self._repo.delete(key)
