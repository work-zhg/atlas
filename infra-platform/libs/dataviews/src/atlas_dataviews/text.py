from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

__all__ = ["literal", "quoted"]


def literal(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int | float | Decimal):
        return str(value)
    if isinstance(value, datetime):
        return f"'{value:%Y-%m-%d %H:%M:%S}'"
    if isinstance(value, date):
        return f"'{value.isoformat()}'"
    said = str(value).replace("\\", "\\\\").replace("'", "''")
    return f"'{said}'"


def quoted(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"
