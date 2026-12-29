from __future__ import annotations

import logging
from dataclasses import replace
from datetime import timedelta
from uuid import UUID

from atlas_base import DEFAULT_TIMEZONE, SOURCE_LOCALE, utcnow
from atlas_tenancy import TenantScope, parse_tenant
from atlas_ucclient import AuthzSnapshot, BatchCache, UserDetail
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AppUser
from ..db.session import fetch_one, get_sessionmaker
from ..errors import AccountDisabled, Forbidden, Unauthorized
from ..i18n import t
from ..outbound import current_identity
from ..settings import Settings
from .principal import Principal
from .uc import UCClient, UCError

__all__ = [
    "AuthService",
    "data_level_cache",
    "language_of",
    "snapshot_cache",
]

log = logging.getLogger("atlas_agent.auth")


_TOUCH_EVERY = timedelta(minutes=10)


type _Key = tuple[UUID, str | None]

snapshot_cache: BatchCache[_Key, AuthzSnapshot] = BatchCache()
data_level_cache: BatchCache[_Key, dict[str, str]] = BatchCache()


def _key(user_id: UUID) -> _Key:
    ident = current_identity()
    return user_id, ident.tenant_id if ident else None


async def language_of(session: AsyncSession, uid: UUID) -> str | None:
    return await session.scalar(select(AppUser.locale).where(AppUser.user_uuid == uid))


class AuthService:
    def __init__(self, session: AsyncSession, settings: Settings, uc: UCClient | None) -> None:
        self.session = session
        self.settings = settings
        self.uc = uc

    def _uc(self) -> UCClient:
        if self.uc is None:
            raise UCError("UC_NOT_CONFIGURED", t("auth.noUserCenter"), 503)
        return self.uc

    async def upsert_user(self, info: UserDetail) -> AppUser:
        uid = UUID(str(info["id"]))
        dept = info["dept"]
        fields = {
            "name": info["name"] or info["account"] or str(uid),
            "external_id": str(uid),
            "account": info["account"],
            "email": info["email"],
            "dept_id": dept["id"] if dept is not None else None,
            "dept_name": dept["path"] if dept is not None else None,
            "locale": info["locale"],
            "timezone": info["timezone"],
            "status": "active" if info["status"] == "active" else "disabled",
            "updated_at": utcnow(),
            "last_seen_at": utcnow(),
        }
        user = await fetch_one(self.session, AppUser, AppUser.user_uuid == uid)
        if user is None:
            try:
                async with self.session.begin_nested():
                    user = AppUser(user_uuid=uid, **fields)
                    self.session.add(user)
                return user
            except IntegrityError:
                user = await fetch_one(self.session, AppUser, AppUser.user_uuid == uid)
                if user is None:
                    raise
        for k, v in fields.items():
            setattr(user, k, v)
        await self.session.flush()
        return user

    async def resolve(
        self, uid: UUID, auth_uid: UUID, *, caller_app: str, tenant_id: str | None
    ) -> Principal:
        snap = await self._snapshot(auth_uid)
        tenant = snap.tenant
        if tenant is None:
            raise Unauthorized(t("auth.noTenant"))
        claimed = parse_tenant(tenant_id)
        if tenant_id and claimed != tenant:
            raise Unauthorized(t("auth.tenantMismatch"))
        TenantScope.bind(tenant)
        if snap.disabled:
            raise AccountDisabled()
        if not snap.can_access:
            raise Forbidden(t("auth.noAccess"))
        user = await fetch_one(self.session, AppUser, AppUser.user_uuid == uid)
        if user is not None and (
            user.last_seen_at is None or utcnow() - user.last_seen_at > _TOUCH_EVERY
        ):
            user.last_seen_at = utcnow()
        return Principal(
            uid=uid,
            auth_uid=auth_uid,
            caller_app=caller_app,
            tenant_id=str(tenant),
            name=user.name if user is not None else "",
            operations=snap.operations,
            data_levels=await self._data_levels(auth_uid),
            locale=user.locale if user is not None else SOURCE_LOCALE,
            timezone=user.timezone if user is not None else DEFAULT_TIMEZONE,
        )

    async def require_active(self, uid: UUID, *, age_s: float = 0) -> None:
        stale = snapshot_cache.forget_older(
            _key(uid), age_s=age_s, ttl_s=self.settings.authz_snapshot_ttl_s
        )
        if stale and (await self._snapshot(uid)).disabled:
            raise AccountDisabled()

    async def _snapshot(self, user_id: UUID) -> AuthzSnapshot:
        return await snapshot_cache.get(
            _key(user_id),
            self.settings.authz_snapshot_ttl_s,
            lambda: self._load_snapshot(user_id),
            keep=lambda snap: snap.can_access and not snap.disabled,
        )

    async def _load_snapshot(self, user_id: UUID) -> AuthzSnapshot:
        uc = self._uc()
        try:
            snap = await uc.authz(user_id)
        except UCError as exc:
            if exc.status_code == 404:
                raise Unauthorized(t("auth.noUser")) from exc
            raise
        if snap.tenant is None:
            raise Unauthorized(t("auth.noTenant"))
        TenantScope.bind(snap.tenant)
        info = await uc.user(user_id)
        if info is None:
            return replace(snap, status="disabled")
        async with get_sessionmaker()() as session:
            user = await AuthService(session, self.settings, uc).upsert_user(info)
            status = user.status
            await session.commit()
        return replace(snap, status=status)

    async def _data_levels(self, user_id: UUID) -> dict[str, str]:
        from .catalog import DATA_TYPE_CODES

        try:
            return await data_level_cache.get(
                _key(user_id),
                self.settings.authz_snapshot_ttl_s,
                lambda: self._uc().data_type_levels(user_id, DATA_TYPE_CODES),
            )
        except UCError:
            log.warning("取数据编码级授权失败，按无处理 user=%s", user_id, exc_info=True)
            return {}
