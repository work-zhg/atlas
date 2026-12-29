from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Sequence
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
from .owner import KeyOwner
from .repository import ApiKeyRepository
from .secret import KeySecret

logger = logging.getLogger(__name__)

__all__ = ["ApiKeys"]


class ApiKeys:
    def __init__(
        self, session: AsyncSession, subjects: Authorization, kms: KmsClient | None = None
    ) -> None:
        self.session = session
        self._repo = ApiKeyRepository(session)
        self._subjects = subjects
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
        key_type: str | None = None,
        status: str | None = None,
        q: str | None = None,
        client_codes: Collection[str] = (),
        mine: UUID | None = None,
        limit: int,
        offset: int = 0,
    ) -> tuple[Sequence[ApiKey], int]:
        return await self._repo.page(
            key_type=key_type,
            status=status,
            q=q,
            client_codes=client_codes,
            mine=mine,
            limit=limit,
            offset=offset,
        )

    async def by_subjects(self, uids: Iterable[str]) -> dict[str, ApiKey]:
        wanted = [UUID(u) for u in dict.fromkeys(uids) if _is_uuid(u)]
        if not wanted:
            return {}
        return {str(k.subject_uid): k for k in await self._repo.by_subjects(wanted)}

    async def apply(self, uid: UUID, *, actor: str) -> tuple[ApiKey, str]:
        if await self.user_key(uid) is not None:
            raise Conflict(t("key.alreadyHave"))
        info = await self._subjects.person(str(uid))
        if info is None or info.get("status") != "active":
            raise Invalid(t("key.youMissing"))
        if info.get("user_type") == "digital":
            raise Invalid(t("key.digitalEmployee"))
        name = str(info.get("name") or info.get("account") or uid)
        key = ApiKey.of(KeyOwner.user(uid), name)
        secret = await self._create(
            key, owner=str(uid), subject_name=f"MCP Key · {name}", actor=actor
        )
        return key, secret

    async def ensure_client(
        self, *, client_type: str, client_code: str, name: str, owner: str, actor: str
    ) -> tuple[ApiKey, bool]:
        whose = KeyOwner.client(client_type, client_code)
        found = await self._repo.owned_by(whose)
        if found is not None:
            if name and name != found.name:
                found.name = name[:200]
            return found, False
        key = ApiKey.of(whose, name or whose.client_code or "")
        try:
            await self._create(
                key, owner=owner, subject_name=f"MCP · {key.name}", actor=actor, nested=True
            )
        except IntegrityError:
            found = await self._repo.owned_by(whose)
            if found is None:
                raise
            return found, False
        return key, True

    async def _create(
        self, key: ApiKey, *, owner: str, subject_name: str, actor: str, nested: bool = False
    ) -> str:
        key.subject_uid = UUID(
            await self._subjects.register_subject(
                ref=f"key:{key.uuid}", name=subject_name, owner=owner
            )
        )
        secret = await self._issue(key)
        key.status, key.created_by = "active", actor
        await self._repo.add(key, nested=nested)
        AuditLog.record(self.session, actor=actor, action="key.create", target=key.target)
        return secret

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
        await self._subjects.set_subject_active(str(key.subject_uid), False)
        AuditLog.record(self.session, actor=actor, action="key.delete", target=key.target)
        await self._repo.delete(key)


def _is_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return False
    return True
