from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from .model import ColumnType

__all__ = ["Cell", "cell_of", "number_of"]

type Cell = str | float | None


def number_of(value: Any) -> float | None:
    found = float(value)
    return found if math.isfinite(found) else None


def cell_of(value: Any, given: ColumnType) -> Cell:
    if value is None:
        return None
    if given is ColumnType.NUMBER:
        return number_of(value)
    if isinstance(value, datetime):
        return f"{value:%Y-%m-%d %H:%M:%S}"
    if isinstance(value, date):
        return value.isoformat()
    return format(value, "f") if isinstance(value, Decimal) else str(value)
