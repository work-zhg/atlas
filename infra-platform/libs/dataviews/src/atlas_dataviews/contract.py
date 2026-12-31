from __future__ import annotations

from typing import Final

__all__ = [
    "CATALOG_VIEW",
    "DATA_TYPE",
    "FRESHNESS_VIEW",
    "PLATFORM_VIEWS",
    "TENANT_COLUMN",
    "TENANT_VIEWS",
    "names_someone",
]

TENANT_VIEWS: Final = "tenant_views"
PLATFORM_VIEWS: Final = "platform_views"
CATALOG_VIEW: Final = "view_catalog"
FRESHNESS_VIEW: Final = "data_freshness"
TENANT_COLUMN: Final = "tenant_uuid"
DATA_TYPE: Final = "DataView"

_SOMEONE = ("user_", "dept_", "agent_", "thread_", "session_", "key_", "call_uuid")


def names_someone(column: str) -> bool:
    return column.lower().startswith(_SOMEONE)
