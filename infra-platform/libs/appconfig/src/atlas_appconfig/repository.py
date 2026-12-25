from __future__ import annotations

import builtins
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from .db import SYSTEM_ROW, affected
from .db import config_table as C
from .db import revision_table as R
from .key import ConfigScope
from .model import ConfigItem, ConfigRevision, VersionConflict
from .types import ValueKind, ValueType

__all__ = ["ConfigRepository"]


def _row_tenant(tenant_uuid: UUID | None) -> UUID:
    return SYSTEM_ROW if tenant_uuid is None else tenant_uuid


def _item(row: Any) -> ConfigItem:
    element = ValueKind(row.element_kind) if row.element_kind else None
    return ConfigItem(
        name=row.key,
        type=ValueType(ValueKind(row.value_kind), element),
        scope=ConfigScope(row.scope),
        tenant_uuid=None if row.tenant_uuid == SYSTEM_ROW else row.tenant_uuid,
        value=row.value,
        version=row.version,
        description=row.description,
        updated_by=row.updated_by,
        updated_at=row.updated_at,
        created_at=row.created_at,
        uuid=row.config_uuid,
    )


def _revision(row: Any) -> ConfigRevision:
    return ConfigRevision(
        config_uuid=row.config_uuid,
        version=row.version,
        value=row.value,
        note=row.note,
        changed_by=row.changed_by,
        created_at=row.created_at,
        uuid=row.revision_uuid,
    )


def _values(item: ConfigItem) -> dict[str, Any]:
    return {
        "config_uuid": item.uuid,
        "key": item.name,
        "scope": item.scope.value,
        "tenant_uuid": _row_tenant(item.tenant_uuid),
        "value_kind": item.type.kind.value,
        "element_kind": item.type.element.value if item.type.element else None,
        "value": item.value,
        "version": item.version,
        "description": item.description,
        "updated_by": item.updated_by,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def _insert_ignoring_conflicts(session: AsyncSession, items: list[ConfigItem]) -> Any:
    values = [_values(i) for i in items]
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert

        stmt = insert(C).values(values)
        return stmt.on_conflict_do_nothing(constraint="uk_app_config_key_tenant")
    if dialect in ("mysql", "mariadb"):
        return sa.insert(C).values(values).prefix_with("IGNORE")
    return sa.insert(C).values(values).prefix_with("OR IGNORE")


def _of(name: str, tenant_uuid: UUID | None) -> Any:
    return sa.and_(C.c.key == name, C.c.tenant_uuid == _row_tenant(tenant_uuid))


class ConfigRepository:
    async def get(
        self, session: AsyncSession, name: str, tenant_uuid: UUID | None = None
    ) -> ConfigItem | None:
        row = (await session.execute(sa.select(C).where(_of(name, tenant_uuid)))).one_or_none()
        return _item(row) if row is not None else None

    async def get_many(
        self, session: AsyncSession, names: list[str], tenant_uuid: UUID | None = None
    ) -> dict[tuple[str, UUID | None], ConfigItem]:
        owners = [SYSTEM_ROW] if tenant_uuid is None else [SYSTEM_ROW, tenant_uuid]
        rows = (
            await session.execute(
                sa.select(C).where(C.c.key.in_(names), C.c.tenant_uuid.in_(owners))
            )
        ).all()
        items = (_item(row) for row in rows)
        return {(i.name, i.tenant_uuid): i for i in items}

    async def marker(self, session: AsyncSession) -> tuple[int, Any]:
        row = (
            await session.execute(
                sa.select(sa.func.count(), sa.func.max(C.c.updated_at)).where(
                    C.c.tenant_uuid == SYSTEM_ROW
                )
            )
        ).one()
        return int(row[0]), row[1]

    async def list(
        self, session: AsyncSession, tenant_uuid: UUID | None = None
    ) -> builtins.list[ConfigItem]:
        rows = (
            await session.execute(
                sa.select(C).where(C.c.tenant_uuid == _row_tenant(tenant_uuid)).order_by(C.c.key)
            )
        ).all()
        return [_item(row) for row in rows]

    async def add(self, session: AsyncSession, item: ConfigItem, revision: ConfigRevision) -> bool:
        result = await session.execute(_insert_ignoring_conflicts(session, [item]))
        if affected(result) != 1:
            return False
        await self._append(session, [revision])
        return True

    async def register(
        self, session: AsyncSession, new: builtins.list[tuple[ConfigItem, ConfigRevision]]
    ) -> dict[tuple[str, UUID | None], ConfigItem]:
        new = sorted(new, key=lambda pair: pair[0].name)
        await session.execute(_insert_ignoring_conflicts(session, [item for item, _ in new]))
        found = await self.get_many(session, [item.name for item, _ in new])
        ours = [rev for item, rev in new if found[(item.name, None)].uuid == item.uuid]
        await self._append(session, ours)
        return found

    async def describe(self, session: AsyncSession, descriptions: dict[str, str]) -> None:
        if descriptions:
            await session.execute(
                sa.update(C)
                .where(C.c.key == sa.bindparam("b_key"))
                .values(description=sa.bindparam("b_description")),
                [{"b_key": k, "b_description": d} for k, d in sorted(descriptions.items())],
            )

    async def lock(self, session: AsyncSession, names: builtins.list[str]) -> dict[str, ConfigItem]:
        rows = await session.execute(
            sa.select(C)
            .where(C.c.key.in_(names), C.c.tenant_uuid == SYSTEM_ROW)
            .order_by(C.c.key)
            .with_for_update()
        )
        return {row.key: _item(row) for row in rows}

    async def save_locked(
        self, session: AsyncSession, changes: builtins.list[tuple[ConfigItem, ConfigRevision]]
    ) -> None:
        if not changes:
            return
        await session.execute(
            sa.update(C)
            .where(C.c.config_uuid == sa.bindparam("b_uuid"))
            .values(
                value=sa.bindparam("b_value"),
                version=sa.bindparam("b_version"),
                updated_by=sa.bindparam("b_by"),
                updated_at=sa.bindparam("b_at"),
            ),
            [
                {
                    "b_uuid": item.uuid,
                    "b_value": item.value,
                    "b_version": item.version,
                    "b_by": item.updated_by,
                    "b_at": item.updated_at,
                }
                for item, _ in changes
            ],
        )
        await self._append(session, [revision for _, revision in changes])

    async def save(
        self,
        session: AsyncSession,
        item: ConfigItem,
        revision: ConfigRevision,
        expected_version: int,
    ) -> None:
        if expected_version == 0:
            if not await self.add(session, item, revision):
                current = await self.get(session, item.name, item.tenant_uuid)
                raise VersionConflict(item.name, 0, current.version if current else 0)
            return
        result = await session.execute(
            sa.update(C)
            .where(_of(item.name, item.tenant_uuid), C.c.version == expected_version)
            .values(
                value=item.value,
                version=item.version,
                updated_by=item.updated_by,
                updated_at=item.updated_at,
            )
        )
        if affected(result) != 1:
            current = await self.get(session, item.name, item.tenant_uuid)
            raise VersionConflict(item.name, expected_version, current.version if current else 0)
        await self._append(session, [revision])

    async def history(
        self, session: AsyncSession, name: str, tenant_uuid: UUID | None = None
    ) -> builtins.list[ConfigRevision]:
        rows = (
            await session.execute(
                sa.select(R)
                .join(C, C.c.config_uuid == R.c.config_uuid)
                .where(_of(name, tenant_uuid))
                .order_by(R.c.version.desc())
            )
        ).all()
        return [_revision(row) for row in rows]

    async def revision(
        self, session: AsyncSession, name: str, version: int, tenant_uuid: UUID | None = None
    ) -> ConfigRevision | None:
        row = (
            await session.execute(
                sa.select(R)
                .join(C, C.c.config_uuid == R.c.config_uuid)
                .where(_of(name, tenant_uuid), R.c.version == version)
            )
        ).one_or_none()
        return _revision(row) if row is not None else None

    async def _append(
        self, session: AsyncSession, revisions: builtins.list[ConfigRevision]
    ) -> None:
        if not revisions:
            return
        await session.execute(
            sa.insert(R),
            [
                {
                    "revision_uuid": r.uuid,
                    "config_uuid": r.config_uuid,
                    "version": r.version,
                    "value": r.value,
                    "note": r.note,
                    "changed_by": r.changed_by,
                    "created_at": r.created_at,
                }
                for r in revisions
            ],
        )
