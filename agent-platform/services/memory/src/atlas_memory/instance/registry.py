from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from typing import TypedDict
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import MemoryInstance, Scope
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from .key import ScopeKey, validate_fields
from .repository import InstanceRepository, ScopeRepository

__all__ = ["InstanceRegistry", "default_data_code", "scope_view"]

_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_DATA_CODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


def default_data_code(code: str) -> str:
    return "Memory" + "".join(part.capitalize() for part in code.split("_"))


class ScopeOut(TypedDict):
    code: str
    description: str
    key_fields: list[str]
    check_permission: bool
    data_code: str | None
    created_at: str
    updated_at: str


def scope_view(s: Scope) -> ScopeOut:
    return {
        "code": s.code,
        "description": s.description,
        "key_fields": list(s.key_fields),
        "check_permission": s.check_permission,
        "data_code": s.data_code,
        "created_at": s.created_at.isoformat(),
        "updated_at": s.updated_at.isoformat(),
    }


class InstanceRegistry:
    def __init__(self, session: AsyncSession) -> None:
        self._scopes = ScopeRepository(session)
        self._instances = InstanceRepository(session)

    async def scopes(self) -> list[Scope]:
        return await self._scopes.all()

    async def find_scope(self, code: str) -> Scope | None:
        return await self._scopes.by_code(code)

    async def scope(self, code: str) -> Scope:
        row = await self._scopes.by_code(code)
        if row is None:
            raise NotFound(t("scope.notFound", code=code), code="SCOPE_NOT_FOUND")
        return row

    async def define_scope(
        self,
        *,
        code: str,
        description: str,
        key_fields: list[str],
        check_permission: bool,
        data_code: str | None,
        actor: str,
    ) -> Scope:
        if not _CODE_RE.match(code):
            raise Invalid(t("scope.codeFormat"))
        if await self._scopes.by_code(code) is not None:
            raise Conflict(t("scope.exists", code=code), code="SCOPE_EXISTS")
        row = Scope(
            code=code,
            description=description.strip(),
            key_fields=validate_fields(key_fields),
            check_permission=check_permission,
            data_code=_data_code(code, data_code, check_permission),
            created_by=actor,
        )
        await self._scopes.add(row)
        return row

    async def update_scope(
        self,
        code: str,
        *,
        description: str | None = None,
        check_permission: bool | None = None,
        data_code: str | None = None,
    ) -> Scope:
        row = await self.scope(code)
        if description is not None:
            row.description = description.strip()
        if check_permission is not None:
            row.check_permission = check_permission
        if data_code is not None or (row.check_permission and not row.data_code):
            row.data_code = _data_code(code, data_code or row.data_code, row.check_permission)
        await self._scopes.flush()
        return row

    async def find(self, scope: Scope, key: ScopeKey) -> MemoryInstance | None:
        return await self._instances.find(scope, key)

    async def lock(self, scope: Scope, key: ScopeKey, *, create: bool) -> MemoryInstance | None:
        return await self._instances.lock(scope, key, create=create)

    async def list(
        self,
        scope: Scope,
        partial: Mapping[str, str],
        *,
        only: Collection[UUID] | None = None,
        limit: int = 200,
    ) -> list[MemoryInstance]:
        return await self._instances.list(scope, partial, only=only, limit=limit)

    async def remove(self, instance: MemoryInstance) -> None:
        await self._instances.delete(instance)


def _data_code(code: str, given: str | None, check: bool) -> str | None:
    value = (given or "").strip() or (default_data_code(code) if check else "")
    if not value:
        return None
    if not _DATA_CODE_RE.match(value):
        raise Invalid(t("scope.dataCodeFormat"))
    return value
