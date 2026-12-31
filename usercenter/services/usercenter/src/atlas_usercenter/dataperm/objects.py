from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.type_access import TypeAccess
from ..db.models import App, DataObject, DataType
from ..errors import Forbidden, NotFound
from ..i18n import t

__all__ = ["DataObjects"]


class DataObjects:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def types_of(self, app: App, data_codes: Iterable[str]) -> dict[str, DataType]:
        rows = {
            t.code: t
            for t in await self.session.scalars(
                select(DataType).where(DataType.code.in_(set(data_codes)))
            )
        }
        if not await TypeAccess(self.session).may_read(app, rows.values()):
            raise Forbidden("DATA_TYPE_NOT_OWNED", t("dataType.notOwned"))
        return rows

    async def type_of(self, app: App, data_code: str) -> DataType:
        dt = (await self.types_of(app, [data_code])).get(data_code)
        if dt is None:
            raise NotFound("DATA_TYPE_NOT_FOUND", t("dataType.notFound"))
        return dt

    async def own_type(self, app: App, data_code: str) -> DataType:
        dt = await self.type_of(app, data_code)
        if not TypeAccess.may_write(app, dt):
            raise Forbidden("DATA_TYPE_READ_ONLY", t("dataType.readOnly"))
        return dt

    async def many(self, dt: DataType, data_ids: Iterable[str]) -> dict[str, DataObject]:
        rows = await self.session.scalars(
            select(DataObject).where(
                DataObject.data_type_uuid == dt.uuid, DataObject.data_id.in_(set(data_ids))
            )
        )
        return {o.data_id: o for o in rows}

    async def one(self, dt: DataType, data_id: str) -> DataObject | None:
        return (await self.many(dt, [data_id])).get(data_id)

    async def require(self, app: App, data_code: str, data_id: str) -> DataObject:
        return await self._found(await self.type_of(app, data_code), data_id)

    async def require_own(self, app: App, data_code: str, data_id: str) -> DataObject:
        return await self._found(await self.own_type(app, data_code), data_id)

    async def _found(self, dt: DataType, data_id: str) -> DataObject:
        obj = await self.one(dt, data_id)
        if obj is None:
            raise NotFound("DATA_NOT_FOUND", t("data.notFound"))
        return obj

    async def labels(self, objects: Iterable[DataObject]) -> dict[UUID, str]:
        rows = list(objects)
        codes = dict(
            (
                await self.session.execute(
                    select(DataType.uuid, DataType.code).where(
                        DataType.uuid.in_({o.data_type_uuid for o in rows})
                    )
                )
            )
            .tuples()
            .all()
        )
        return {o.uuid: f"{codes[o.data_type_uuid]} · {o.data_name or o.data_id}" for o in rows}

    async def label(self, obj: DataObject) -> str:
        return (await self.labels([obj]))[obj.uuid]

    async def counts_by_type(self, dt_uuids: Iterable[UUID]) -> dict[UUID, int]:
        rows = await self.session.execute(
            select(DataObject.data_type_uuid, func.count())
            .where(DataObject.data_type_uuid.in_(list(dt_uuids)))
            .group_by(DataObject.data_type_uuid)
        )
        return {dt: int(n) for dt, n in rows}
