from __future__ import annotations

import builtins
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import localize

from .i18n import t
from .key import ConfigKey, ConfigScope
from .model import DEPLOY, ConfigItem, ConfigRevision
from .repository import ConfigRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = ["AppConfig", "ConfigEntry", "ScopeMismatch", "TypeChanged", "UnknownKey"]


class TypeChanged(TypeError):
    pass


class UnknownKey(LookupError):
    pass


class ScopeMismatch(ValueError):
    pass


@dataclass(frozen=True)
class ConfigEntry:
    key: ConfigKey[Any]
    item: ConfigItem
    inherited: ConfigItem | None = None

    @property
    def overridden(self) -> bool:
        return self.item.value is not None

    @property
    def effective(self) -> Any:
        return self.item.effective(self.key.default, self.inherited)


class AppConfig:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], keys: Iterable[ConfigKey[Any]]
    ) -> None:
        self._sessions = sessions
        self._keys: dict[str, ConfigKey[Any]] = {}
        for key in keys:
            if key.name in self._keys:
                raise ValueError(f"配置 {key.name} 声明了两次")
            self._keys[key.name] = key
        self._repo = ConfigRepository()

    @property
    def keys(self) -> dict[str, ConfigKey[Any]]:
        return dict(self._keys)

    async def register(self) -> None:
        async with self._sessions() as session:
            found = await self._repo.get_many(session, list(self._keys))
            missing = [k for k in self._keys.values() if (k.name, None) not in found]
            if missing:
                found |= await self._repo.register(
                    session,
                    [
                        ConfigItem.registered(k.name, k.type, k.description, k.scope)
                        for k in missing
                    ],
                )
            for key in self._keys.values():
                existing = found[(key.name, None)]
                if existing.type != key.type:
                    raise TypeChanged(
                        f"配置 {key.name} 在库里是 {existing.type.describe()}，代码声明的是 "
                        f"{key.type.describe()}：要改类型就换一个 key 名"
                    )
                if existing.scope != key.scope:
                    raise TypeChanged(
                        f"配置 {key.name} 在库里是 {existing.scope}，代码声明的是 {key.scope}："
                        "要改作用域就换一个 key 名"
                    )
            await self._repo.describe(
                session,
                {
                    k.name: k.description
                    for k in self._keys.values()
                    if found[(k.name, None)].description != k.description
                },
            )
            await session.commit()

    async def get[T](self, key: ConfigKey[T], *, tenant_uuid: UUID | None = None) -> T:
        (value,) = await self.get_many(key, tenant_uuid=tenant_uuid)
        return value

    async def get_many(
        self, *keys: ConfigKey[Any], tenant_uuid: UUID | None = None
    ) -> tuple[Any, ...]:
        if tenant_uuid is None and any(k.scope is ConfigScope.TENANT for k in keys):
            names = [k.name for k in keys if k.scope is ConfigScope.TENANT]
            raise ScopeMismatch(f"读租户设置 {names} 要给出租户")
        async with self._sessions() as session:
            items = await self._repo.get_many(session, [k.name for k in keys], tenant_uuid)
        return tuple(self._effective(k, items, tenant_uuid) for k in keys)

    @staticmethod
    def _effective(
        key: ConfigKey[Any],
        items: dict[tuple[str, UUID | None], ConfigItem],
        tenant_uuid: UUID | None,
    ) -> Any:
        system = items.get((key.name, None))
        own = items.get((key.name, tenant_uuid)) if key.scope is ConfigScope.TENANT else None
        if own is not None:
            return own.effective(key.default, system)
        return key.default if system is None else system.effective(key.default)

    async def stored(self, names: Iterable[str]) -> dict[str, Any]:
        async with self._sessions() as session:
            items = await self._repo.get_many(session, list(names), None)
        return {name: item.value for (name, tenant), item in items.items() if tenant is None}

    async def marker(self) -> tuple[int, Any]:
        async with self._sessions() as session:
            return await self._repo.marker(session)

    async def list(
        self, scope: ConfigScope | None = None, *, tenant_uuid: UUID | None = None
    ) -> builtins.list[ConfigEntry]:
        async with self._sessions() as session:
            system = {i.name: i for i in await self._repo.list(session)}
            own = (
                {i.name: i for i in await self._repo.list(session, tenant_uuid)}
                if tenant_uuid is not None
                else {}
            )
        entries = []
        for name, key in sorted(self._keys.items()):
            if name not in system:
                continue
            if tenant_uuid is not None:
                if key.scope is not ConfigScope.TENANT:
                    continue
                item = own.get(name) or system[name].for_tenant(tenant_uuid)
                entries.append(ConfigEntry(key, item, system[name]))
            elif scope is None or key.scope is scope:
                entries.append(ConfigEntry(key, system[name]))
        return entries

    async def entry(self, name: str, *, tenant_uuid: UUID | None = None) -> ConfigEntry:
        key = self._key(name)
        self._check_tenant(key, tenant_uuid)
        async with self._sessions() as session:
            system = await self._repo.get(session, name)
            own = await self._repo.get(session, name, tenant_uuid) if tenant_uuid else None
        if system is None:
            raise UnknownKey(t("config.notRegistered", name=name))
        if tenant_uuid is None:
            return ConfigEntry(key, system)
        return ConfigEntry(key, own or system.for_tenant(tenant_uuid), system)

    async def set(
        self,
        name: str,
        value: Any | None,
        *,
        tenant_uuid: UUID | None = None,
        expected_version: int,
        by: str,
        note: str = "",
    ) -> ConfigEntry:
        key = self._key(name)
        self._check_tenant(key, tenant_uuid)
        async with self._sessions() as session:
            system = await self._repo.get(session, name)
            if system is None:
                raise UnknownKey(t("config.notRegistered", name=name))
            item = system
            if tenant_uuid is not None:
                item = await self._repo.get(session, name, tenant_uuid) or system.for_tenant(
                    tenant_uuid
                )
            if value is not None:
                value = key.check_value(value)
            revision = item.change(value, expected_version=expected_version, by=by, note=note)
            await self._repo.save(session, item, revision, expected_version)
            await session.commit()
        return ConfigEntry(key, item, system if tenant_uuid is not None else None)

    async def seed(self, values: Mapping[str, Any], *, by: str = DEPLOY) -> builtins.list[str]:
        keys = {name: self._key(name) for name in values}
        checked = {n: keys[n].check_value(v) for n, v in values.items() if v is not None}
        async with self._sessions() as session:
            items = await self._repo.lock(session, list(checked))
            unregistered = [name for name in checked if name not in items]
            if unregistered:
                raise UnknownKey(f"配置 {unregistered} 还没登记")
            fresh = [name for name in checked if items[name].value is None]
            changes = [
                (
                    items[name],
                    items[name].change(
                        checked[name],
                        expected_version=items[name].version,
                        by=by,
                        note="部署时写入的初始值",
                    ),
                )
                for name in fresh
            ]
            await self._repo.save_locked(session, changes)
            await session.commit()
        return fresh

    async def history(
        self, name: str, *, tenant_uuid: UUID | None = None
    ) -> builtins.list[ConfigRevision]:
        key = self._key(name)
        self._check_tenant(key, tenant_uuid)
        async with self._sessions() as session:
            return await self._repo.history(session, name, tenant_uuid)

    async def rollback(
        self,
        name: str,
        to_version: int,
        *,
        tenant_uuid: UUID | None = None,
        expected_version: int,
        by: str,
    ) -> ConfigEntry:
        key = self._key(name)
        self._check_tenant(key, tenant_uuid)
        async with self._sessions() as session:
            target = await self._repo.revision(session, name, to_version, tenant_uuid)
        if target is None:
            raise UnknownKey(t("config.noVersion", name=name, version=to_version))
        return await self.set(
            name,
            target.value,
            tenant_uuid=tenant_uuid,
            expected_version=expected_version,
            by=by,
            note=localize(t("revision.rolledBack", version=to_version)),
        )

    @staticmethod
    def _check_tenant(key: ConfigKey[Any], tenant_uuid: UUID | None) -> None:
        if tenant_uuid is not None and key.scope is not ConfigScope.TENANT:
            raise ScopeMismatch(t("config.systemOnly", name=key.name))

    def _key(self, name: str) -> ConfigKey[Any]:
        try:
            return self._keys[name]
        except KeyError as exc:
            raise UnknownKey(t("config.notDeclared", name=name)) from exc
