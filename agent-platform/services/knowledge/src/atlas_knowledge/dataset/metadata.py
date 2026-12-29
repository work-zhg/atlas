from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import MetadataField
from ..errors import Invalid
from ..i18n import t
from .fields import BUILTIN_FIELDS, FieldDef, normalize_value
from .repository import DatasetRepository

__all__ = ["MetadataSchema", "field_def"]


def field_def(row: MetadataField) -> FieldDef:
    return FieldDef(
        name=row.name,
        type=row.type,
        multi=row.multi,
        options=tuple(row.options or ()),
        description=row.description,
        llm_extract=row.llm_extract,
    )


class MetadataSchema:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = DatasetRepository(session)

    async def fields(self, dataset_uuids: list[UUID]) -> dict[str, dict[str, FieldDef]]:
        out = {str(u): dict(BUILTIN_FIELDS) for u in dataset_uuids}
        if dataset_uuids:
            for r in await self._repo.fields(dataset_uuids):
                out[str(r.dataset_uuid)][r.name] = field_def(r)
        return out

    async def normalize(self, dataset_uuid: UUID, raw: Any) -> dict[str, Any] | None:
        if raw in (None, {}):
            return None
        if not isinstance(raw, dict):
            raise Invalid(t("metadata.mustBeObject"))
        fields = (await self.fields([dataset_uuid]))[str(dataset_uuid)]
        out: dict[str, Any] = {}
        for k, v in raw.items():
            f = fields.get(k)
            if f is None or k in BUILTIN_FIELDS:
                raise Invalid(t("metadata.undefined", field=k))
            if v is None:
                continue
            if isinstance(v, list) and not f.multi:
                raise Invalid(t("metadata.notMultiple", field=k))
            out[k] = normalize_value(f, v)
        return out or None
