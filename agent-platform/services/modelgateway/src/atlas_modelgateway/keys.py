from __future__ import annotations

import logging
import secrets as pysecrets
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from atlas_base import Text, load_text, localize, uuid7
from sqlalchemy import ColumnElement, func, or_, select, true, type_coerce
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditLog
from .crypto import CipherError
from .db.models import GwApiKey, KeyType
from .errors import Forbidden, Invalid, NotFound, Unavailable
from .i18n import t
from .kms import ModelSecrets
from .notify import ConfigNotifier
from .perms import SubjectModels, SubjectsCache
from .registry import ModelRegistry
from .shared.kernel import Interface, ModelCaps, key_digest

__all__ = ["KeyLimits", "KeyService", "mask"]

logger = logging.getLogger(__name__)

_CODE_MAX = 128
RESET_GRACE = timedelta(minutes=10)


def mask(tail: str | None) -> str | None:
    return f"sk-…{tail}" if tail else None


def _new_secret() -> str:
    return f"sk-{pysecrets.token_urlsafe(36)}"


def _digests_of(key: GwApiKey) -> list[str]:
    return [d for d in (key.secret_digest, key.prev_digest) if d]


@dataclass(frozen=True)
class KeyLimits:
    monthly_budget: Decimal | None = None
    rpm: int | None = None
    expires_at: datetime | None = None

    @classmethod
    def of(cls, key: GwApiKey) -> KeyLimits:
        return cls(key.monthly_budget, key.rpm, key.expires_at)

    @classmethod
    def cap_of(cls, key: GwApiKey) -> KeyLimits:
        return cls(key.cap_monthly_budget, key.cap_rpm, key.cap_expires_at)

    def within(self, cap: KeyLimits) -> KeyLimits:
        return KeyLimits(
            _within(
                self.monthly_budget,
                cap.monthly_budget,
                lambda v: t(
                    "key.overBudgetCap",
                    amount=f"{v:f}",
                ),
            ),
            _within(
                self.rpm,
                cap.rpm,
                lambda v: t("key.overRpmCap", count=v),
            ),
            _within(
                self.expires_at,
                cap.expires_at,
                lambda v: t(
                    "key.overExpiryCap",
                    time=f"{v:%Y-%m-%d %H:%M}",
                ),
            ),
        )

    def moved(self, old: KeyLimits, new: KeyLimits) -> KeyLimits:
        return KeyLimits(
            _moved(self.monthly_budget, old.monthly_budget, new.monthly_budget),
            _moved(self.rpm, old.rpm, new.rpm),
            _moved(self.expires_at, old.expires_at, new.expires_at),
        )


def _within[T: (Decimal, int, datetime)](
    value: T | None, cap: T | None, says: Callable[[T], str]
) -> T | None:
    if cap is None:
        return value
    if value is None:
        return cap
    if value > cap:
        raise Invalid(says(cap))
    return value


def _moved[T: (Decimal, int, datetime)](value: T | None, old: T | None, new: T | None) -> T | None:
    if value is None or value == old or (new is not None and value > new):
        return new
    return value


class KeyService:
    def __init__(
        self,
        session: AsyncSession,
        registry: ModelRegistry,
        subjects: SubjectsCache,
        secrets: ModelSecrets,
    ) -> None:
        self.session = session
        self.registry = registry
        self.subjects = subjects
        self.secrets = secrets

    async def get(self, uuid: UUID) -> GwApiKey:
        key = await self.session.scalar(select(GwApiKey).where(GwApiKey.uuid == uuid))
        if key is None:
            raise NotFound(t("key.notFound"))
        return key

    async def user_keys(self, uid: UUID) -> list[GwApiKey]:
        return list(
            await self.session.scalars(
                select(GwApiKey)
                .where(GwApiKey.key_type == "user", GwApiKey.user_uuid == uid)
                .order_by(GwApiKey.created_at)
            )
        )

    async def user_key(self, uid: UUID, key_uuid: UUID) -> GwApiKey:
        key = await self.get(key_uuid)
        if key.key_type != "user" or key.user_uuid != uid:
            raise NotFound(t("key.notFound"))
        return key

    async def client_key(self, client_type: str, client_code: str) -> GwApiKey | None:
        return await self.session.scalar(
            select(GwApiKey).where(
                GwApiKey.key_type == "client",
                GwApiKey.client_type == client_type,
                GwApiKey.client_code == client_code.strip(),
            )
        )

    async def page(
        self,
        *,
        key_type: str | None = None,
        client_type: str | None = None,
        status: str | None = None,
        q: str | None = None,
        limit: int,
        offset: int = 0,
    ) -> tuple[Sequence[GwApiKey], int]:
        where: list[ColumnElement[bool]] = []
        if key_type:
            where.append(GwApiKey.key_type == key_type)
        if client_type:
            where.append(GwApiKey.client_type == client_type)
        if status:
            where.append(GwApiKey.status == status)
        if needle := (q or "").strip():
            where.append(
                or_(
                    GwApiKey.name.icontains(needle, autoescape=True),
                    GwApiKey.label.icontains(needle, autoescape=True),
                    GwApiKey.client_code.icontains(needle, autoescape=True),
                )
            )
        rows = await self.session.scalars(
            select(GwApiKey)
            .where(*where)
            .order_by(GwApiKey.created_at.desc(), GwApiKey.id.desc())
            .limit(limit)
            .offset(offset)
        )
        total = await self.session.scalar(select(func.count(GwApiKey.id)).where(*where))
        return rows.all(), int(total or 0)

    async def names(self, uuids: Collection[UUID]) -> dict[UUID, str]:
        rows = await self.session.execute(
            select(GwApiKey.uuid, GwApiKey.name, GwApiKey.name_text, GwApiKey.label).where(
                GwApiKey.uuid.in_(uuids)
            )
        )
        titles = {uuid: (load_text(saved, name) or "", label) for uuid, name, saved, label in rows}
        return {
            uuid: t("key.named", name=title, label=label) if label else title
            for uuid, (title, label) in titles.items()
        }

    async def counts_by_model(self) -> dict[str, int]:
        model = func.jsonb_array_elements_text(
            type_coerce(GwApiKey.models, postgresql.JSONB)
        ).table_valued("value")
        rows = await self.session.execute(
            select(model.c.value, func.count(GwApiKey.id))
            .select_from(GwApiKey)
            .join(model, true())
            .group_by(model.c.value)
        )
        return {name: count for name, count in rows}

    async def containing(self, model: str) -> list[GwApiKey]:
        jsonb = type_coerce(GwApiKey.models, postgresql.JSONB)
        return list(await self.session.scalars(select(GwApiKey).where(jsonb.contains([model]))))

    async def reveal(self, key: GwApiKey) -> str | None:
        if key.key_type != "client":
            return None
        try:
            return await self.secrets.client_key(key)
        except CipherError:
            logger.error("客户端 Key %s 的原文（旧列）解不开", key.uuid)
            return None

    async def allowed(
        self, key_type: KeyType, user: UUID | None, *, fresh: bool = False
    ) -> dict[str, Any]:
        models = await self.registry.catalog()
        users = [] if key_type == "client" else [str(user)]
        usable = await self._usable_by(users, fresh=fresh)
        return {n: m for n, m in models.items() if _allows(m, usable.get(str(user)), key_type)}

    async def _usable_by(self, users: Collection[str], *, fresh: bool) -> dict[str, SubjectModels]:
        infos = await self.subjects.infos(users, fresh=fresh)
        active = [u for u in users if (info := infos[u]) is not None and info.active]
        return await self.subjects.usable_many(active, fresh=fresh)

    async def refresh(self, keys: Sequence[GwApiKey], *, fresh: bool = False) -> int:
        if not keys:
            return 0
        models = await self.registry.catalog()
        users = {str(k.user_uuid) for k in keys if k.key_type == "user"}
        usable = await self._usable_by(users, fresh=fresh)
        changed = 0
        for key in keys:
            mine = usable.get(str(key.user_uuid))
            effective = [
                n
                for n in key.models or []
                if (m := models.get(n)) is not None and _allows(m, mine, key.key_type)
            ]
            if effective == list(key.effective_models or []):
                continue
            key.effective_models = effective
            changed += 1
            ConfigNotifier.mark(
                self.session,
                tenant=key.tenant_uuid,
                tenant_changed=False,
                keys_changed=True,
                evict_digests=_digests_of(key),
            )
        return changed

    async def refresh_after(self, keys: Sequence[GwApiKey], *, fresh: bool = False) -> int:
        try:
            return await self.refresh(keys, fresh=fresh)
        except Unavailable:
            logger.warning("重算 %d 把 Key 的有效模型失败，等定期任务", len(keys), exc_info=True)
            return 0

    async def _validate_models(self, key: GwApiKey, models: Sequence[str]) -> list[str]:
        models = list(dict.fromkeys(m.strip() for m in models if m.strip()))
        allowed = await self.allowed(key.key_type, key.user_uuid, fresh=True)
        bad = [m for m in models if m not in allowed]
        if bad:
            raise Invalid(t("key.modelsNotAllowed", models=list(bad)), models=bad)
        return models

    async def create_user_key(
        self, uid: UUID, *, label: str, models: Sequence[str], limits: KeyLimits | None = None
    ) -> tuple[GwApiKey, str]:
        info = await self.subjects.info(str(uid), fresh=True)
        if info is None or not info.active:
            raise Invalid(t("key.userMissing"))
        key = GwApiKey(
            uuid=uuid7(),
            key_type="user",
            user_uuid=uid,
            name=info.name,
            label=(label or localize(t("key.mine"))).strip()[:100],
            models=[],
            status="active",
            created_by=str(uid),
        )
        key.models = await self._validate_models(key, models)
        self._apply_limits(key, limits or KeyLimits())
        secret = await self._issue(key, keep_original=False)
        self.session.add(key)
        await self.session.flush()
        await self.refresh([key])
        AuditLog.record(
            self.session,
            actor=str(uid),
            action="key.create",
            target=_target(key),
            models=key.models,
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )
        return key, secret

    async def ensure_client(
        self,
        *,
        client_type: str,
        client_code: str,
        name: str,
        actor: str,
        default_public: bool = False,
    ) -> tuple[GwApiKey, bool]:
        client_code = client_code.strip()
        if not client_code or len(client_code) > _CODE_MAX:
            raise Invalid(t("key.badClientCode", count=_CODE_MAX))
        found = await self.client_key(client_type, client_code)
        if found is not None:
            if name:
                found.title = name
            return found, False
        key = GwApiKey(
            uuid=uuid7(),
            key_type="client",
            client_type=client_type,
            client_code=client_code,
            title=name or client_code,
            models=[],
            status="pending",
            created_by=actor,
        )
        if default_public:
            models = await self.registry.catalog()
            key.models = sorted(
                n
                for n, m in models.items()
                if m.visibility == "public"
                and m.enabled
                and ModelCaps.from_json(m.caps).serves(Interface.CHAT)
            )
            if key.models:
                key.status = "active"
                await self._issue(key, keep_original=True)
        try:
            async with self.session.begin_nested():
                self.session.add(key)
                await self.session.flush()
        except IntegrityError:
            found = await self.client_key(client_type, client_code)
            if found is None:
                raise
            return found, False
        await self.refresh([key])
        AuditLog.record(
            self.session,
            actor=actor,
            action="key.client.create",
            target=_target(key),
            models=key.models,
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )
        return key, True

    async def rename_client(self, key: GwApiKey, name: str) -> None:
        key.title = name

    async def assign(self, key: GwApiKey, models: Sequence[str], *, actor: str) -> str | None:
        key.models = await self._validate_models(key, models)
        secret: str | None = None
        if key.status == "pending" and key.models:
            secret = await self._issue(key, keep_original=True)
            key.status = "active"
        await self.refresh([key])
        AuditLog.record(
            self.session, actor=actor, action="key.assign", target=_target(key), models=key.models
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )
        return secret

    async def update(
        self,
        key: GwApiKey,
        *,
        label: str | None = None,
        models: Sequence[str] | None = None,
        limits: KeyLimits | None = None,
        actor: str,
    ) -> str | None:
        secret = None
        if label is not None:
            key.label = label.strip()[:100]
        if limits is not None:
            self._apply_limits(key, limits.within(KeyLimits.cap_of(key)))
        if models is not None:
            secret = await self.assign(key, models, actor=actor)
        else:
            ConfigNotifier.mark(
                self.session,
                tenant=key.tenant_uuid,
                tenant_changed=False,
                keys_changed=True,
                evict_digests=_digests_of(key),
            )
        return secret

    async def cap(self, key: GwApiKey, cap: KeyLimits, *, actor: str) -> None:
        if key.key_type != "user":
            raise Invalid(t("key.clientHasNoCap"))
        _check_limits(cap)
        limits = KeyLimits.of(key).moved(KeyLimits.cap_of(key), cap)
        key.cap_monthly_budget = cap.monthly_budget
        key.cap_rpm = cap.rpm
        key.cap_expires_at = cap.expires_at
        self._apply_limits(key, limits)
        AuditLog.record(
            self.session,
            actor=actor,
            action="key.cap",
            target=_target(key),
            monthly_budget=None if cap.monthly_budget is None else str(cap.monthly_budget),
            rpm=cap.rpm,
            expires_at=cap.expires_at.isoformat() if cap.expires_at else None,
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )

    async def reset(self, key: GwApiKey, *, actor: str) -> str:
        if key.status == "pending":
            raise Invalid(t("key.nothingToReset"))
        evict = _digests_of(key)
        if key.key_type == "client" and key.secret_digest:
            key.prev_digest, key.prev_until = key.secret_digest, datetime.now(UTC) + RESET_GRACE
        secret = await self._issue(key, keep_original=key.key_type == "client")
        evict.extend(_digests_of(key))
        AuditLog.record(self.session, actor=actor, action="key.reset", target=_target(key))
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=evict,
        )
        return secret

    async def block(self, key: GwApiKey, *, reason: str = "", actor: str) -> None:
        if key.status == "pending":
            raise Invalid(t("key.nothingToBlock"))
        evict = _digests_of(key)
        key.status = "blocked"
        key.blocked_for = reason if isinstance(reason, Text) else reason.strip()
        key.prev_digest = key.prev_until = None
        AuditLog.record(
            self.session,
            actor=actor,
            action="key.block",
            target=_target(key),
            reason=key.block_reason,
        )
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=evict,
        )

    async def unblock(self, key: GwApiKey, *, actor: str) -> None:
        if key.status != "blocked":
            return
        key.status = "active"
        key.blocked_for = ""
        AuditLog.record(self.session, actor=actor, action="key.unblock", target=_target(key))
        ConfigNotifier.mark(
            self.session,
            tenant=key.tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=_digests_of(key),
        )

    async def delete(self, key: GwApiKey, *, actor: str) -> None:
        evict = _digests_of(key)
        tenant_uuid = key.tenant_uuid
        AuditLog.record(self.session, actor=actor, action="key.delete", target=_target(key))
        await self.session.delete(key)
        await self.session.flush()
        ConfigNotifier.mark(
            self.session,
            tenant=tenant_uuid,
            tenant_changed=False,
            keys_changed=True,
            evict_digests=evict,
        )

    def ensure_owner(self, key: GwApiKey, uid: UUID) -> None:
        if key.key_type != "user" or key.user_uuid != uid:
            raise Forbidden(t("key.notYours"))

    async def _issue(self, key: GwApiKey, *, keep_original: bool) -> str:
        secret = _new_secret()
        key.secret_digest = key_digest(secret)
        key.secret_tail = secret[-4:]
        key.secret_kms = await self.secrets.seal_client_key(secret) if keep_original else None
        key.secret = None
        key.rotated_at = datetime.now(UTC)
        return secret

    @staticmethod
    def _apply_limits(key: GwApiKey, limits: KeyLimits) -> None:
        _check_limits(limits)
        key.monthly_budget = limits.monthly_budget
        key.rpm = limits.rpm
        key.expires_at = limits.expires_at


def _check_limits(limits: KeyLimits) -> None:
    if limits.monthly_budget is not None and limits.monthly_budget < 0:
        raise Invalid(t("key.budgetNegative"))
    if limits.rpm is not None and limits.rpm < 1:
        raise Invalid(t("key.rpmTooSmall"))


def _allows(model: Any, usable: SubjectModels | None, key_type: KeyType) -> bool:
    if key_type == "client":
        return True
    return usable is not None and (model.visibility == "public" or usable.allows(model.name))


def _target(key: GwApiKey) -> str:
    if key.key_type == "user":
        return f"key:user:{key.user_uuid}:{key.uuid}"
    return f"key:client:{key.client_type}:{key.client_code}"
