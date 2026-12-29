from __future__ import annotations

import re
from typing import Any, ClassVar

from ...i18n import t
from ..model import ConnectionSpec, DbKind
from .base import DbError, DbErrorKind, SqlWriter
from .mysql import BUCKETS, MySqlProtocolDialect, MySqlWriter

__all__ = ["StarRocksDialect"]

_READ_PRIVS = frozenset({"SELECT", "USAGE"})
_GRANT = re.compile(r"\bGRANT (?P<what>.+?) (?:ON|TO) ")
_ROLE = re.compile(r"'(\w+)'")
_LOST_COLUMN = re.compile(r"Column '([^']+)' cannot be resolved", re.IGNORECASE)
_LOST_DATABASE = re.compile(r"Unknown database '", re.IGNORECASE)


class _Writer(MySqlWriter):
    buckets: ClassVar[dict[str, str]] = BUCKETS | {
        "week": "DATE_FORMAT(DATE_TRUNC('week', {c}), '%%Y-%%m-%%d')"
    }


class StarRocksDialect(MySqlProtocolDialect):
    kind = DbKind.STARROCKS

    async def version(self, session: Any) -> str:
        try:
            rows = await session.fetch("SELECT CURRENT_VERSION()", ())
            raw = str(rows.rows[0][0]) if rows.rows else ""
        except DbError:
            raw = ""
        return f"StarRocks {raw.split('-')[0].split(' ')[0]}".strip()

    async def can_write(self, session: Any, spec: ConnectionSpec) -> bool:
        seen: set[str] = set()
        todo = ["SHOW GRANTS"]
        # 逐个：角色套着角色，一般没有或只有一层
        while todo:
            try:
                rows = await session.fetch(todo.pop(), ())
            except DbError:
                if seen:
                    return True
                continue
            for row in rows.rows:
                m = _GRANT.search(" ".join(str(v) for v in row if v is not None))
                for what in m["what"].split(",") if m else ():
                    role = _ROLE.fullmatch(what.strip())
                    if role is None:
                        if what.strip().upper() not in _READ_PRIVS:
                            return True
                    elif role[1] not in seen:
                        seen.add(role[1])
                        todo.append(f"SHOW GRANTS FOR ROLE '{role[1]}'")
        return False

    def writer(self) -> SqlWriter:
        return _Writer()

    def translate(self, exc: BaseException) -> DbError:
        msg = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
        m = _LOST_COLUMN.search(msg)
        if m:
            column = m[1].split(".")[-1].strip("`")
            return DbError(DbErrorKind.MISSING_COLUMN, t("db.noColumn", msg=msg), column=column)
        if _LOST_DATABASE.search(msg):
            return DbError(DbErrorKind.NO_DATABASE, t("db.noDatabase", msg=msg))
        return super().translate(exc)
