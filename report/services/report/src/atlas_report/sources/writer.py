from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from atlas_dataviews import literal, quoted

from ..connections import SqlWriter

__all__ = ["ViewWriter"]

_BUCKETS = {
    "day": "DATE_FORMAT({c}, '%Y-%m-%d')",
    "week": "DATE_FORMAT(DATE_TRUNC('week', {c}), '%Y-%m-%d')",
    "month": "DATE_FORMAT({c}, '%Y-%m')",
    "quarter": "CONCAT(YEAR({c}), '-Q', QUARTER({c}))",
    "year": "DATE_FORMAT({c}, '%Y')",
}


class ViewWriter(SqlWriter):
    def quote(self, name: str) -> str:
        return quoted(name)

    def param(self, value: Any) -> str:
        return literal(value)

    def time_bucket(self, col: str, grain: str) -> str:
        return _BUCKETS[grain].format(c=col)

    def to_float(self, expr: str) -> str:
        return f"CAST({expr} AS DOUBLE)"

    def date_param(self, value: Any) -> str:
        return f"CAST({literal(value)} AS DATE)"

    def in_values(self, col: str, values: Sequence[Any]) -> str:
        return f"{col} IN ({', '.join(literal(v) for v in values)})"
