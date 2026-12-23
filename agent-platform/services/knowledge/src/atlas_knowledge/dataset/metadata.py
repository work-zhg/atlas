"""库的元数据字段表（c4-model/knowledge/code-dataset.html · MetadataSchema）。

文档、检索、向量索引都从这里取字段、规范化取值；字段的增删在 DatasetService，文档赋值在
document/documents.py。
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import MetadataField
from ..errors import Invalid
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
        """库 uuid → {字段名: 定义}（含内置字段）。"""
        out = {str(u): dict(BUILTIN_FIELDS) for u in dataset_uuids}
        if dataset_uuids:
            for r in await self._repo.fields(dataset_uuids):
                out[str(r.dataset_uuid)][r.name] = field_def(r)
        return out

    async def normalize(self, dataset_uuid: UUID, raw: Any) -> dict[str, Any] | None:
        """校验、规范化一份文档或分段的元数据值；空的返回 None。"""
        if raw in (None, {}):
            return None
        if not isinstance(raw, dict):
            raise Invalid("metadata 必须是对象")
        fields = (await self.fields([dataset_uuid]))[str(dataset_uuid)]
        out: dict[str, Any] = {}
        for k, v in raw.items():
            f = fields.get(k)
            if f is None or k in BUILTIN_FIELDS:
                raise Invalid(f"没有元数据字段：{k}（先在知识库里定义）")
            if v is None:
                continue
            if isinstance(v, list) and not f.multi:
                raise Invalid(f"字段 {k} 不是多值字段")
            out[k] = normalize_value(f, v)
        return out or None
