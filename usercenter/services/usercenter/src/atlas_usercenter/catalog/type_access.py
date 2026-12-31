from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from uuid import UUID

from atlas_base import uuid7
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import App, DataType, DataTypeReader
from ..errors import Invalid
from ..i18n import t

__all__ = ["TypeAccess"]


class TypeAccess:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def may_write(app: App, data_type: DataType) -> bool:
        return data_type.app_uuid == app.uuid

    async def may_read(self, app: App, data_types: Iterable[DataType]) -> bool:
        others = {d.uuid for d in data_types if not self.may_write(app, d)}
        if not others:
            return True
        allowed = await self.session.scalars(
            select(DataTypeReader.data_type_uuid).where(
                DataTypeReader.data_type_uuid.in_(others), DataTypeReader.app_uuid == app.uuid
            )
        )
        return others <= set(allowed)

    async def readers(self, type_uuids: Iterable[UUID]) -> dict[UUID, list[str]]:
        out: dict[UUID, list[str]] = {uuid: [] for uuid in type_uuids}
        if out:
            for uuid, code in await self.session.execute(
                select(DataTypeReader.data_type_uuid, App.code)
                .join(App, App.uuid == DataTypeReader.app_uuid)
                .where(DataTypeReader.data_type_uuid.in_(list(out)))
                .order_by(DataTypeReader.id)
            ):
                out[uuid].append(code or "")
        return out

    async def set_readers(self, wanted: Mapping[UUID, Sequence[str]]) -> None:
        if not wanted:
            return
        codes = {c for given in wanted.values() for c in given}
        apps = {
            a.code: a.uuid
            for a in await self.session.scalars(select(App).where(App.code.in_(codes)))
        }
        if missing := sorted(codes - apps.keys()):
            raise Invalid("APP_NOT_FOUND", t("app.missing", missing=missing), field="readers")
        await self.session.execute(
            delete(DataTypeReader).where(DataTypeReader.data_type_uuid.in_(list(wanted)))
        )
        self.session.add_all(
            DataTypeReader(uuid=uuid7(), data_type_uuid=type_uuid, app_uuid=apps[code])
            for type_uuid, given in wanted.items()
            for code in dict.fromkeys(given)
        )
        await self.session.flush()
