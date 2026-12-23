"""Apache Doris：MySQL 协议连 FE（mysql.py 是共用部分）。"""

from __future__ import annotations

import re
from typing import Any

from ..model import ConnectionSpec, DbKind
from .base import DbError
from .mysql import MySqlProtocolDialect

__all__ = ["DorisDialect"]

#: 有其中任何一项就算账号能写（只提醒）
_WRITE_PRIVS = ("LOAD_PRIV", "ALTER_PRIV", "CREATE_PRIV", "DROP_PRIV", "ADMIN_PRIV", "NODE_PRIV")


class DorisDialect(MySqlProtocolDialect):
    kind = DbKind.DORIS

    async def version(self, session: Any) -> str:
        try:
            rows = await session.fetch("SELECT @@version_comment", ())
            raw = str(rows.rows[0][0]) if rows.rows else ""
        except DbError:
            raw = ""
        m = re.search(r"doris-(\d+(?:\.\d+)+)", raw, re.IGNORECASE)
        if m:
            return f"Doris {m.group(1)}"
        return f"Doris（{raw}）" if raw else "Doris"

    async def can_write(self, session: Any, spec: ConnectionSpec) -> bool:
        return any(p in line for line in await self.grants(session) for p in _WRITE_PRIVS)
