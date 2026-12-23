"""StarRocks：MySQL 协议连 FE（mysql.py 是共用部分）。版本、授权的写法和报错的说法与 Doris 不同。"""

from __future__ import annotations

import re
from typing import Any, ClassVar

from ..model import ConnectionSpec, DbKind
from .base import DbError, DbErrorKind, SqlWriter
from .mysql import BUCKETS, MySqlProtocolDialect, MySqlWriter

__all__ = ["StarRocksDialect"]

#: 「GRANT 权限, … ON 对象 TO USER …」里除了这几样都算能写（只提醒）
_READ_PRIVS = frozenset({"SELECT", "USAGE"})
_GRANT = re.compile(r"\bGRANT (?P<what>.+?) (?:ON|TO) ")
#: 授的是角色：GRANT 'a', 'b' TO …
_ROLE = re.compile(r"'(\w+)'")
_LOST_COLUMN = re.compile(r"Column '([^']+)' cannot be resolved", re.IGNORECASE)
_LOST_DATABASE = re.compile(r"Unknown database '", re.IGNORECASE)


class _Writer(MySqlWriter):
    # date_trunc 的周从周一开始，DATE 和 DATETIME 都能用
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
        # 4.1.9-6df1b41
        return f"StarRocks {raw.split('-')[0].split(' ')[0]}".strip()

    async def can_write(self, session: Any, spec: ConnectionSpec) -> bool:
        """顺着角色往下找。自己的角色有什么权限谁都能看；看不了的（内置的管理角色）当能写。"""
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
        # 字段、表、库不在了，它报的都是「分析 SQL 出错」，错误码分不出来，只能看文字
        msg = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
        m = _LOST_COLUMN.search(msg)
        if m:
            column = m[1].split(".")[-1].strip("`")
            return DbError(DbErrorKind.MISSING_COLUMN, f"字段不存在：{msg}", column=column)
        if _LOST_DATABASE.search(msg):
            return DbError(DbErrorKind.NO_DATABASE, f"库不存在：{msg}")
        return super().translate(exc)
