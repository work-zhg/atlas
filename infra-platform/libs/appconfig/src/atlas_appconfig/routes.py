from __future__ import annotations

import builtins
from collections.abc import Callable
from datetime import datetime
from typing import Any, Protocol, cast
from uuid import UUID

from atlas_base import localize, said
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .i18n import t
from .key import ConfigScope
from .model import DEPLOY, SYSTEM, ConfigRevision, VersionConflict
from .service import AppConfig, ConfigEntry, ScopeMismatch, UnknownKey
from .types import TypeMismatch

__all__ = ["ConfigGuard", "ConfigRoutes", "TenantConfigGuard"]


class ConfigGuard(Protocol):
    async def view(self, request: Request) -> str: ...
    async def edit(self, request: Request) -> str: ...


class TenantConfigGuard(ConfigGuard, Protocol):
    async def tenant(self, request: Request) -> UUID: ...


class ConfigOut(BaseModel):
    key: str
    type: str
    scope: str = Field(description="system = 系统参数；tenant = 租户设置")
    description: str
    default: Any
    value: Any | None = Field(description="库里覆盖的值；null = 用默认值（租户设置：用系统值）")
    inherited: Any | None = Field(
        default=None, description="租户设置的系统值（看某个租户的值时才有）"
    )
    effective: Any
    overridden: bool
    restart: bool = False
    secret: bool = Field(
        default=False,
        description="含有密钥：value、inherited、effective 都是 null，设没设过看 overridden",
    )
    version: int
    updated_by: str
    updated_at: datetime


class ConfigRevisionOut(BaseModel):
    version: int
    value: Any | None = Field(description="null = 默认值；含有密钥的参数一律是 null")
    overridden: bool = Field(description="这一版设了值；false = 用默认值")
    note: str
    changed_by: str
    created_at: datetime


class SetIn(BaseModel):
    value: Any | None = None
    expected_version: int
    note: str = Field(default="", max_length=500)


class RollbackIn(BaseModel):
    to_version: int
    expected_version: int


def _by(who: str, operator: Callable[[str], str]) -> str:
    return t("revision.deployment") if who == DEPLOY else operator(who)


def _note(r: ConfigRevision) -> str:
    if r.changed_by == SYSTEM and r.version == 1:
        return t("revision.registered")
    return t("revision.seeded") if r.changed_by == DEPLOY else r.note


def _out(entry: ConfigEntry, operator: Callable[[str], str]) -> ConfigOut:
    item, secret = entry.item, entry.key.secret
    inherited = entry.inherited.value if entry.inherited is not None else None
    return ConfigOut(
        key=item.name,
        type=item.type.describe(),
        scope=entry.key.scope.value,
        description=localize(entry.key.description),
        default=entry.key.default,
        value=None if secret else item.value,
        inherited=None if secret else inherited,
        effective=None if secret else entry.effective,
        overridden=entry.overridden,
        restart=entry.key.restart,
        secret=secret,
        version=item.version,
        updated_by=localize(_by(item.updated_by, operator)),
        updated_at=item.updated_at,
    )


def _rev(r: ConfigRevision, operator: Callable[[str], str], *, secret: bool) -> ConfigRevisionOut:
    return ConfigRevisionOut(
        version=r.version,
        value=None if secret else r.value,
        overridden=r.value is not None,
        note=localize(_note(r)),
        changed_by=localize(_by(r.changed_by, operator)),
        created_at=r.created_at,
    )


class ConfigRoutes:
    def __init__(
        self,
        config: AppConfig,
        guard: ConfigGuard,
        *,
        scope: ConfigScope = ConfigScope.SYSTEM,
        prefix: str = "/configs",
        who: Callable[[str], str] = str,
    ) -> None:
        if scope is ConfigScope.TENANT and not hasattr(guard, "tenant"):
            raise TypeError("租户设置的管理接口要用 TenantConfigGuard（多一个 tenant(request)）")
        self._config = config
        self._guard = guard
        self._scope = scope
        self._who = who
        self.router = APIRouter(prefix=prefix, tags=["app-config"])
        self.router.add_api_route("", self.list, methods=["GET"], response_model=list[ConfigOut])
        self.router.add_api_route("/{key}", self.get, methods=["GET"], response_model=ConfigOut)
        self.router.add_api_route("/{key}", self.put, methods=["PUT"], response_model=ConfigOut)
        self.router.add_api_route(
            "/{key}/revisions",
            self.revisions,
            methods=["GET"],
            response_model=list[ConfigRevisionOut],
        )
        self.router.add_api_route(
            "/{key}/rollback", self.rollback, methods=["POST"], response_model=ConfigOut
        )

    async def _tenant(self, request: Request) -> UUID | None:
        if self._scope is not ConfigScope.TENANT:
            return None
        return await cast(TenantConfigGuard, self._guard).tenant(request)

    def _secret(self, key: str) -> bool:
        declared = self._config.keys.get(key)
        return declared is not None and declared.secret

    def _refuse_secret(self, key: str) -> None:
        if self._secret(key):
            raise HTTPException(422, t("config.secret", key=key))

    async def list(self, request: Request) -> list[ConfigOut]:
        await self._guard.view(request)
        tenant = await self._tenant(request)
        return [_out(e, self._who) for e in await self._config.list(tenant_uuid=tenant)]

    async def get(self, key: str, request: Request) -> ConfigOut:
        await self._guard.view(request)
        tenant = await self._tenant(request)
        return _out(await _call(self._config.entry(key, tenant_uuid=tenant)), self._who)

    async def put(self, key: str, body: SetIn, request: Request) -> ConfigOut:
        by = await self._guard.edit(request)
        self._refuse_secret(key)
        tenant = await self._tenant(request)
        entry = await _call(
            self._config.set(
                key,
                body.value,
                tenant_uuid=tenant,
                expected_version=body.expected_version,
                by=by,
                note=body.note,
            )
        )
        return _out(entry, self._who)

    async def revisions(self, key: str, request: Request) -> builtins.list[ConfigRevisionOut]:
        await self._guard.view(request)
        tenant = await self._tenant(request)
        history = await _call(self._config.history(key, tenant_uuid=tenant))
        return [_rev(r, self._who, secret=self._secret(key)) for r in history]

    async def rollback(self, key: str, body: RollbackIn, request: Request) -> ConfigOut:
        by = await self._guard.edit(request)
        self._refuse_secret(key)
        tenant = await self._tenant(request)
        entry = await _call(
            self._config.rollback(
                key,
                body.to_version,
                tenant_uuid=tenant,
                expected_version=body.expected_version,
                by=by,
            )
        )
        return _out(entry, self._who)


async def _call(coro: Any) -> Any:
    try:
        return await coro
    except UnknownKey as exc:
        raise HTTPException(404, said(exc)) from exc
    except VersionConflict as exc:
        raise HTTPException(409, said(exc)) from exc
    except (TypeMismatch, ScopeMismatch) as exc:
        raise HTTPException(422, said(exc)) from exc
