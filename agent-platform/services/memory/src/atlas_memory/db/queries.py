from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

__all__ = ["json_contains"]


def json_contains(column: Any, value: Mapping[str, Any] | list[Any]) -> Any:
    return column.op("@>")(sa.type_coerce(value, postgresql.JSONB))
