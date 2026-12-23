"""几个仓储共用的查询片段。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

__all__ = ["json_contains"]


def json_contains(column: Any, value: Mapping[str, Any] | list[Any]) -> Any:
    """JSONB 包含（@>）。列类型是 JSON/JSONB 变体，通用 JSON 比较器没有 contains。

    ★ 用 type_coerce 而不是 cast(json.dumps(…), JSONB)：后者会让 JSONB 的绑定处理器把那段
      字符串再序列化一次，变成一个 JSON 字符串，包含判断永远为假。
    """
    return column.op("@>")(sa.type_coerce(value, postgresql.JSONB))
