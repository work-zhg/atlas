from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from ..db.models import MetadataType
from ..errors import Invalid

__all__ = ["BUILTIN_FIELDS", "FieldDef", "normalize_value"]


@dataclass(frozen=True)
class FieldDef:
    name: str
    type: MetadataType
    multi: bool = False
    options: tuple[str, ...] = ()
    description: str = ""
    llm_extract: bool = False


BUILTIN_FIELDS: dict[str, FieldDef] = {
    "doc_type": FieldDef("doc_type", "string", description="文档类型（扩展名，如 pdf、docx）"),
    "author": FieldDef("author", "string", description="上传人"),
    "uploaded_at": FieldDef("uploaded_at", "date", description="上传时间"),
}


def _iso(v: Any) -> str:
    if isinstance(v, datetime):
        dt = v if v.tzinfo else v.replace(tzinfo=UTC)
    elif isinstance(v, date):
        dt = datetime(v.year, v.month, v.day, tzinfo=UTC)
    else:
        text = str(v).strip().replace("Z", "+00:00")
        if len(text) == 4 and text.isdigit():
            text = f"{text}-01-01"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError as exc:
            raise Invalid(f"日期格式不对：{v}") from exc
        dt = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_value(f: FieldDef, value: Any) -> Any:
    if isinstance(value, list):
        return [normalize_value(f, v) for v in value]
    if f.type == "number":
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise Invalid(f"字段 {f.name} 要求数字，收到 {value!r}") from exc
    if f.type == "date":
        return _iso(value)
    text = str(value).strip()
    if f.type == "enum" and f.options and text not in f.options:
        raise Invalid(f"字段 {f.name} 的取值只能是 {'、'.join(f.options)}")
    return text
