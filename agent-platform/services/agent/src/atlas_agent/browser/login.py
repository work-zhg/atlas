from __future__ import annotations

import base64
import ipaddress
import json
import logging
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlsplit
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import affected
from atlas_tenancy import TenantScope
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr
from sqlalchemy import Table, delete, func, select

from ..db.models import BrowserLogin
from ..errors import CapabilityUnavailable
from ..i18n import t

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = [
    "BrowserNotConfigured",
    "KeyRing",
    "LoginRepository",
    "LoginVault",
    "Sealed",
    "Site",
    "SiteLogin",
    "SiteSummary",
    "StateBundle",
    "StateCipher",
]

logger = logging.getLogger(__name__)

_NONCE = 12


class BrowserNotConfigured(CapabilityUnavailable):
    pass


@cache
def _psl() -> Any:
    from publicsuffixlist import PublicSuffixList

    return PublicSuffixList()


@dataclass(frozen=True, order=True)
class Site:
    name: str

    @classmethod
    def of(cls, domain: str) -> Site:
        host = domain.strip().lstrip(".").rstrip(".").lower()
        if not host:
            raise ValueError("域名为空")
        try:
            ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            return cls(_psl().privatesuffix(host) or host)
        return cls(host)

    @classmethod
    def of_origin(cls, origin: str) -> Site:
        host = urlsplit(origin).hostname
        if not host:
            raise ValueError(f"不是一个源：{origin!r}")
        return cls.of(host)

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class StateBundle:
    cookies: tuple[Mapping[str, Any], ...] = ()
    origins: tuple[Mapping[str, Any], ...] = ()

    @classmethod
    def parse(cls, data: Mapping[str, Any] | None) -> StateBundle:
        data = data or {}
        cookies = tuple(c for c in data.get("cookies") or () if isinstance(c, Mapping))
        origins = tuple(o for o in data.get("origins") or () if isinstance(o, Mapping))
        return cls(cookies, origins)

    @classmethod
    def loads(cls, raw: bytes | str) -> StateBundle:
        return cls.parse(json.loads(raw))

    def dump(self) -> dict[str, Any]:
        return {
            "cookies": [dict(c) for c in self.cookies],
            "origins": [dict(o) for o in self.origins],
        }

    def dumps(self) -> bytes:
        return json.dumps(self.dump(), ensure_ascii=False, separators=(",", ":")).encode()

    def empty(self) -> bool:
        return not self.cookies and not self.origins

    def sites(self) -> set[Site]:
        return set(self.split_by_site())

    def split_by_site(self) -> dict[Site, StateBundle]:
        cookies: dict[Site, list[Mapping[str, Any]]] = {}
        origins: dict[Site, list[Mapping[str, Any]]] = {}
        for cookie in self.cookies:
            try:
                site = Site.of(str(cookie.get("domain") or ""))
            except ValueError:
                continue
            cookies.setdefault(site, []).append(cookie)
        for origin in self.origins:
            try:
                site = Site.of_origin(str(origin.get("origin") or ""))
            except ValueError:
                continue
            origins.setdefault(site, []).append(origin)
        return {
            site: StateBundle(tuple(cookies.get(site, ())), tuple(origins.get(site, ())))
            for site in sorted(cookies.keys() | origins.keys())
        }

    def only(self, sites: Iterable[Site]) -> StateBundle:
        keep = set(sites)
        return StateBundle.merge(
            part for site, part in self.split_by_site().items() if site in keep
        )

    def without_expired(self, now: datetime) -> StateBundle:
        stamp = now.timestamp()
        alive = tuple(c for c in self.cookies if not _expired_cookie(c, stamp))
        return StateBundle(alive, self.origins)

    def expires_at(self) -> datetime | None:
        stamps = []
        for cookie in self.cookies:
            expires = _expires(cookie)
            if expires is None:
                return None
            stamps.append(expires)
        return datetime.fromtimestamp(max(stamps), UTC) if stamps else None

    @staticmethod
    def merge(parts: Iterable[StateBundle]) -> StateBundle:
        cookies: list[Mapping[str, Any]] = []
        origins: list[Mapping[str, Any]] = []
        for part in parts:
            cookies.extend(part.cookies)
            origins.extend(part.origins)
        return StateBundle(tuple(cookies), tuple(origins))


def _expires(cookie: Mapping[str, Any]) -> float | None:
    try:
        value = float(cookie.get("expires", -1))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _expired_cookie(cookie: Mapping[str, Any], now: float) -> bool:
    expires = _expires(cookie)
    return expires is not None and expires <= now


class KeyRing:
    def __init__(self, keys: Mapping[int, SecretStr]) -> None:
        self._keys: dict[int, bytes] = {}
        for version, secret in keys.items():
            raw = base64.b64decode(secret.get_secret_value())
            if len(raw) != 32:
                raise ValueError(f"登录态密钥版本 {version} 不是 32 字节（AES-256）")
            self._keys[int(version)] = raw

    def configured(self) -> bool:
        return bool(self._keys)

    def current(self) -> tuple[int, bytes]:
        if not self._keys:
            raise BrowserNotConfigured(t("browser.noStateKeys"))
        version = max(self._keys)
        return version, self._keys[version]

    def get(self, version: int) -> bytes:
        try:
            return self._keys[version]
        except KeyError as exc:
            raise BrowserNotConfigured(t("browser.stateKeyVersion", version=version)) from exc


@dataclass(frozen=True)
class Sealed:
    data: bytes
    key_version: int


class StateCipher:
    def __init__(self, keys: KeyRing) -> None:
        self._keys = keys

    def seal(self, user: UUID, site: Site, data: bytes) -> Sealed:
        version, key = self._keys.current()
        nonce = os.urandom(_NONCE)
        return Sealed(nonce + AESGCM(key).encrypt(nonce, data, _aad(user, site)), version)

    def open(self, user: UUID, site: Site, sealed: Sealed) -> bytes:
        key = self._keys.get(sealed.key_version)
        nonce, body = sealed.data[:_NONCE], sealed.data[_NONCE:]
        return AESGCM(key).decrypt(nonce, body, _aad(user, site))


def _aad(user: UUID, site: Site) -> bytes:
    return f"{user}|{site.name}".encode()


@dataclass(frozen=True)
class SiteLogin:
    user_uuid: UUID
    site: Site
    sealed: Sealed
    captured_at: datetime
    captured_from: UUID | None = None
    expires_at: datetime | None = None

    def newer_than(self, other: SiteLogin) -> bool:
        return self.captured_at > other.captured_at

    def expired(self, now: datetime) -> bool:
        return self.expires_at is not None and self.expires_at <= now

    @classmethod
    def of_row(cls, row: BrowserLogin) -> SiteLogin:
        return cls(
            user_uuid=row.user_uuid,
            site=Site(row.site),
            sealed=Sealed(bytes(row.sealed), row.key_version),
            captured_at=row.captured_at,
            captured_from=row.captured_from,
            expires_at=row.expires_at,
        )


@dataclass(frozen=True)
class SiteSummary:
    """「我的登录」里的一行：没有内容，只有站点和时间。"""

    site: str
    captured_at: datetime
    captured_from: UUID | None
    expires_at: datetime | None
    expired: bool


class LoginRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert_newer(self, logins: Sequence[SiteLogin]) -> set[Site]:
        if not logins:
            return set()
        rows = [
            {
                "login_uuid": uuid7(),
                "user_uuid": x.user_uuid,
                "site": x.site.name,
                "sealed": x.sealed.data,
                "key_version": x.sealed.key_version,
                "captured_at": x.captured_at,
                "captured_from": x.captured_from,
                "expires_at": x.expires_at,
                "tenant_uuid": TenantScope.require(),
            }
            for x in logins
        ]
        table = cast(Table, BrowserLogin.__table__)
        dialect = self._session.bind.dialect.name if self._session.bind else "postgresql"
        newer = ("sealed", "key_version", "captured_from", "expires_at", "captured_at")
        if dialect in ("mysql", "mariadb"):
            from sqlalchemy.dialects.mysql import insert as mysql_insert

            stmt: Any = mysql_insert(table).values(rows)
            fresher = table.c.captured_at < stmt.inserted.captured_at
            await self._session.execute(
                stmt.on_duplicate_key_update(
                    [("updated_at", func.if_(fresher, func.now(), table.c.updated_at))]
                    + [(c, func.if_(fresher, stmt.inserted[c], table.c[c])) for c in newer]
                )
            )
            mine = select(table.c.site).where(
                table.c.user_uuid.in_({x.user_uuid for x in logins}),
                table.c.sealed.in_([x.sealed.data for x in logins]),
            )
            return {Site(name) for name in await self._session.scalars(mine)}
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        stmt = pg_insert(table).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_uuid", "site"],
            set_={c: stmt.excluded[c] for c in newer} | {"updated_at": func.now()},
            where=table.c.captured_at < stmt.excluded.captured_at,
        ).returning(table.c.site)
        return {Site(name) for name in await self._session.scalars(stmt)}

    async def of_user(self, user: UUID) -> list[SiteLogin]:
        stmt = (
            select(BrowserLogin).where(BrowserLogin.user_uuid == user).order_by(BrowserLogin.site)
        )
        return [SiteLogin.of_row(r) for r in (await self._session.execute(stmt)).scalars()]

    async def sites_of(self, user: UUID) -> set[Site]:
        stmt = select(BrowserLogin.site).where(BrowserLogin.user_uuid == user)
        return {Site(s) for s in (await self._session.execute(stmt)).scalars()}

    async def get(self, user: UUID, site: Site) -> SiteLogin | None:
        stmt = select(BrowserLogin).where(
            BrowserLogin.user_uuid == user, BrowserLogin.site == site.name
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return None if row is None else SiteLogin.of_row(row)

    async def delete(self, user: UUID, site: Site) -> bool:
        stmt = delete(BrowserLogin).where(
            BrowserLogin.user_uuid == user, BrowserLogin.site == site.name
        )
        return bool(affected(await self._session.execute(stmt)))


class LoginVault:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        cipher: StateCipher,
        *,
        clock: Any = None,
    ) -> None:
        self._sessions = sessions
        self._cipher = cipher
        self._clock = clock or (lambda: datetime.now(UTC))

    async def save(
        self,
        user: UUID,
        bundle: StateBundle,
        *,
        sites: Iterable[Site] | None = None,
        thread: UUID | None = None,
        captured_at: datetime | None = None,
    ) -> list[Site]:
        at = captured_at or self._clock()
        parts = bundle.split_by_site()
        async with self._sessions() as session:
            repo = LoginRepository(session)
            wanted = set(sites) if sites is not None else await repo.sites_of(user)
            logins = [
                SiteLogin(
                    user_uuid=user,
                    site=site,
                    sealed=self._cipher.seal(user, site, part.dumps()),
                    captured_at=at,
                    captured_from=thread,
                    expires_at=part.expires_at(),
                )
                for site, part in parts.items()
                if site in wanted
            ]
            written = await repo.upsert_newer(logins)
            await session.commit()
        return [x.site for x in logins if x.site in written]

    async def load(self, user: UUID) -> StateBundle:
        now = self._clock()
        async with self._sessions() as session:
            logins = await LoginRepository(session).of_user(user)
        parts = []
        for login in logins:
            if login.expired(now):
                continue
            try:
                plain = self._cipher.open(user, login.site, login.sealed)
            except (InvalidTag, BrowserNotConfigured, ValueError):
                logger.warning("用户 %s 在 %s 上的登录态解不开，跳过", user, login.site)
                continue
            parts.append(StateBundle.loads(plain).without_expired(now))
        return StateBundle.merge(parts)

    async def stored_sites(self, user: UUID) -> set[Site]:
        async with self._sessions() as session:
            return await LoginRepository(session).sites_of(user)

    async def stored_origins(self, user: UUID) -> set[str]:
        bundle = await self.load(user)
        return {str(o["origin"]) for o in bundle.origins if o.get("origin")}

    async def sites(self, user: UUID) -> list[SiteSummary]:
        now = self._clock()
        async with self._sessions() as session:
            logins = await LoginRepository(session).of_user(user)
        return [
            SiteSummary(
                site=login.site.name,
                captured_at=login.captured_at,
                captured_from=login.captured_from,
                expires_at=login.expires_at,
                expired=login.expired(now),
            )
            for login in logins
        ]

    async def forget(self, user: UUID, site: Site) -> bool:
        async with self._sessions() as session:
            removed = await LoginRepository(session).delete(user, site)
            await session.commit()
        return removed
