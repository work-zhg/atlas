"""PostgreSQL 的账号和权限。一个服务一个库，库里这几个角色：

    <服务>_owner      属主：表、视图、函数都归它；不能登录
    <服务>_migrate    迁移：登录后自动变成属主，所以它建的东西归属主；只在升级库时用
    <服务>_app        运行权限的集合：读写数据，不能建表、改表、删表；不能登录
    <服务>_app_a/_b   运行：继承上面那份权限。两个轮着用，换口令就是换到另一个上去
    export_<名字>     抽数：只读导出视图，给数据平台

★ 可以重复跑：现状和清单不一样就改回来，一样就什么都不动。
★ 只管自己清单里的角色和库，不碰别的。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import asyncpg

from .scram import scram_verifier
from .settings import ServiceAccounts
from .vault import Credential

__all__ = ["Connections", "PostgresAccounts", "Roles"]

EXPORT_SCHEMA = "export"
_CONNECT_TIMEOUT_S = 15
#: 改属主要锁表：等这么久拿不到就放弃这次，不堵住正在跑的查询
_LOCK_TIMEOUT = "10s"
#: 都不给的特权
_PLAIN = "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
_READ_WRITE = "SELECT, INSERT, UPDATE, DELETE"


@dataclass(frozen=True)
class Roles:
    """一个服务的几个角色叫什么。"""

    service: str
    export: str | None = None

    @property
    def owner(self) -> str:
        return f"{self.service}_owner"

    @property
    def migrate(self) -> str:
        return f"{self.service}_migrate"

    @property
    def app(self) -> str:
        return f"{self.service}_app"

    @property
    def runtime(self) -> tuple[str, str]:
        return f"{self.app}_a", f"{self.app}_b"

    @property
    def reader(self) -> str | None:
        return f"export_{self.export}" if self.export else None

    def other(self, role: str) -> str:
        a, b = self.runtime
        return b if role == a else a


@dataclass(frozen=True)
class Connections:
    """一个账号现在的连接：几个，都是谁（副本名）。"""

    count: int
    clients: tuple[str, ...] = ()


def _id(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _script(statements: Sequence[str]) -> str:
    """几条合成一次发过去：要么都生效，要么都不生效。"""
    return ";\n".join(statements)


#: 库里归别人的东西 → 改成归属主。跟着表走的（表自带的序列、索引、行类型）不用单独改，扩展里的不碰
_FOREIGN_OBJECTS = """
WITH ours AS (
  SELECT oid, nspname FROM pg_namespace
  WHERE nspname NOT LIKE 'pg\\_%' AND nspname <> 'information_schema'
), extension_member AS (SELECT objid FROM pg_depend WHERE deptype = 'e')
SELECT format('ALTER SCHEMA %I OWNER TO %I', n.nspname, $1::text) AS sql
  FROM pg_namespace n JOIN ours USING (oid)
  WHERE pg_get_userbyid(n.nspowner) NOT IN ($1::text, 'pg_database_owner')
UNION ALL
SELECT format('ALTER %s %I.%I OWNER TO %I',
              CASE c.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW'
                             WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END,
              o.nspname, c.relname, $1::text)
  FROM pg_class c JOIN ours o ON o.oid = c.relnamespace
  WHERE c.relkind IN ('r', 'p', 'v', 'm', 'S') AND pg_get_userbyid(c.relowner) <> $1::text
    AND c.oid NOT IN (SELECT objid FROM extension_member)
    AND NOT (c.relkind = 'S' AND EXISTS (
      SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype IN ('a', 'i')))
UNION ALL
SELECT format('ALTER ROUTINE %s OWNER TO %I', p.oid::regprocedure, $1::text)
  FROM pg_proc p JOIN ours o ON o.oid = p.pronamespace
  WHERE pg_get_userbyid(p.proowner) <> $1::text
    AND p.oid NOT IN (SELECT objid FROM extension_member)
UNION ALL
SELECT format('ALTER TYPE %I.%I OWNER TO %I', o.nspname, t.typname, $1::text)
  FROM pg_type t JOIN ours o ON o.oid = t.typnamespace
  WHERE pg_get_userbyid(t.typowner) <> $1::text AND t.typtype IN ('e', 'd', 'r')
    AND t.oid NOT IN (SELECT objid FROM extension_member)
"""

#: 运行账号对每张表实际有的权限，多一样少一样都算跑偏
_TABLE_RIGHTS = """
SELECT format('%I.%I', n.nspname, c.relname) AS name,
       has_table_privilege($1, c.oid, 'SELECT') AND has_table_privilege($1, c.oid, 'INSERT')
         AND has_table_privilege($1, c.oid, 'UPDATE') AND has_table_privilege($1, c.oid, 'DELETE')
         AS usable,
       has_table_privilege($1, c.oid, 'TRUNCATE') OR has_table_privilege($1, c.oid, 'REFERENCES')
         OR has_table_privilege($1, c.oid, 'TRIGGER') AS excessive
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p') AND n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema'
"""


class PostgresAccounts:
    def __init__(self, url: str, password: str | None = None) -> None:
        """url：管理员账号的连接地址。password 不给就用 url 里写的。"""
        self._url = url.replace("postgresql+asyncpg://", "postgresql://")
        self._password = password

    @asynccontextmanager
    async def _connect(
        self, database: str | None = None, login: Credential | None = None
    ) -> AsyncIterator[asyncpg.Connection]:
        parts = urlsplit(self._url)
        url = urlunsplit(parts._replace(path=f"/{database}")) if database else self._url
        who: dict[str, Any] = {"password": self._password} if self._password else {}
        if login:
            who = {"user": login.username, "password": login.password}
        conn = await asyncpg.connect(url, timeout=_CONNECT_TIMEOUT_S, **who)
        try:
            yield conn
        finally:
            await conn.close()

    @asynccontextmanager
    async def exclusive(self, waiting: Callable[[], None]) -> AsyncIterator[None]:
        """同一时间只有一个账号任务在改；别人拿着就等，等之前调一次 waiting。

        ★ 部署时的核对和换口令撞在一起，会把刚启用、还没人连上来的账号当成闲着的停掉。
        进程没了锁自动放开。"""
        key = "hashtextextended('atlas:accounts', 0)"
        async with self._connect() as conn:
            if not await conn.fetchval(f"SELECT pg_try_advisory_lock({key})"):
                waiting()
                await conn.execute(f"SELECT pg_advisory_lock({key})")
            yield

    # ------------------------------------------------------------ 照清单建

    async def ensure(self, service: str, spec: ServiceAccounts) -> list[str]:
        """建齐角色、库、权限。返回做了哪些改动之前就已经跑偏的地方（空 = 本来就对）。"""
        roles = Roles(service, spec.export)
        drift = await self.inspect(service, spec)
        async with self._connect() as conn:
            await conn.execute(_script(self._role_statements(roles, spec)))
            await self._drop_extra_memberships(conn, roles)
            exists = await conn.fetchval(
                "SELECT 1 FROM pg_database WHERE datname = $1", spec.database
            )
            if not exists:
                await conn.execute(f"CREATE DATABASE {_id(spec.database)} OWNER {_id(roles.owner)}")
            await conn.execute(_script(self._database_statements(roles, spec.database)))
        async with self._connect(spec.database) as conn:
            await conn.execute(f"SET lock_timeout = {_text(_LOCK_TIMEOUT)}")
            # 逐个：改属主要锁表，一张一个短事务；合成一次会把整个库的表一起锁住
            for row in await conn.fetch(_FOREIGN_OBJECTS, roles.owner):
                await conn.execute(row["sql"])
            await conn.execute(_script(await self._grants(conn, roles)))
        return drift

    @staticmethod
    def _role_statements(r: Roles, spec: ServiceAccounts) -> list[str]:
        names = [r.owner, r.migrate, r.app, *r.runtime, *([r.reader] if r.reader else [])]
        out = [
            f"DO $$ BEGIN CREATE ROLE {_id(n)} NOLOGIN; "
            "EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$"
            for n in names
        ]
        out += [
            f"ALTER ROLE {_id(r.owner)} NOLOGIN {_PLAIN}",
            f"ALTER ROLE {_id(r.app)} NOLOGIN {_PLAIN}",
            f"ALTER ROLE {_id(r.migrate)} {_PLAIN} CONNECTION LIMIT 10",
            f"GRANT {_id(r.owner)} TO {_id(r.migrate)}",
        ]
        for name in r.runtime:
            out += [
                f"ALTER ROLE {_id(name)} INHERIT {_PLAIN} CONNECTION LIMIT {spec.connections}",
                f"GRANT {_id(r.app)} TO {_id(name)}",
            ]
        if r.reader:
            out += [
                f"ALTER ROLE {_id(r.reader)} NOINHERIT {_PLAIN} CONNECTION LIMIT 20",
                f"ALTER ROLE {_id(r.reader)} SET default_transaction_read_only = on",
            ]
        return out

    @staticmethod
    async def _drop_extra_memberships(conn: asyncpg.Connection, r: Roles) -> None:
        """有人手工把运行账号加进了别的角色：收回。"""
        expected = {(r.migrate, r.owner), *((name, r.app) for name in r.runtime)}
        rows = await conn.fetch(
            "SELECT m.rolname AS member, g.rolname AS grp FROM pg_auth_members x "
            "JOIN pg_roles m ON m.oid = x.member JOIN pg_roles g ON g.oid = x.roleid "
            "WHERE m.rolname = ANY($1::text[])",
            [r.owner, r.migrate, r.app, *r.runtime],
        )
        extra = [
            f"REVOKE {_id(row['grp'])} FROM {_id(row['member'])}"
            for row in rows
            if (row["member"], row["grp"]) not in expected
        ]
        if extra:
            await conn.execute(_script(extra))

    @staticmethod
    def _database_statements(r: Roles, database: str) -> list[str]:
        db = _id(database)
        who = ", ".join(_id(n) for n in [r.app, r.migrate, *([r.reader] if r.reader else [])])
        return [
            f"ALTER DATABASE {db} OWNER TO {_id(r.owner)}",
            # ★ 新建的库默认谁都能连：不收回，拿到别的服务的账号就能进来
            f"REVOKE ALL ON DATABASE {db} FROM PUBLIC",
            f"GRANT CONNECT ON DATABASE {db} TO {who}",
            # 迁移账号一登录就变成属主：建出来的表归属主，不归某个能登录的账号
            f"ALTER ROLE {_id(r.migrate)} IN DATABASE {db} SET role = {_text(r.owner)}",
        ]

    @staticmethod
    async def _grants(conn: asyncpg.Connection, r: Roles) -> list[str]:
        app, owner = _id(r.app), _id(r.owner)
        schemas = [
            _id(row["nspname"])
            for row in await conn.fetch(
                "SELECT nspname FROM pg_namespace WHERE nspname NOT LIKE 'pg\\_%' "
                "AND nspname NOT IN ('information_schema', $1)",
                EXPORT_SCHEMA,
            )
        ]
        listed = ", ".join(schemas)
        out = [
            f"REVOKE ALL ON SCHEMA {listed} FROM PUBLIC, {app}",
            f"REVOKE ALL ON ALL TABLES IN SCHEMA {listed} FROM PUBLIC, {app}",
            f"GRANT USAGE ON SCHEMA {listed} TO {app}",
            f"GRANT {_READ_WRITE} ON ALL TABLES IN SCHEMA {listed} TO {app}",
            f"GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA {listed} TO {app}",
            # 以后迁移新建的表，自动带上同样的权限
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} GRANT {_READ_WRITE} ON TABLES TO {app}",
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} "
            f"GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {app}",
        ]
        if r.reader:
            reader, schema = _id(r.reader), _id(EXPORT_SCHEMA)
            out += [
                f"CREATE SCHEMA IF NOT EXISTS {schema} AUTHORIZATION {owner}",
                f"REVOKE ALL ON SCHEMA {schema} FROM PUBLIC",
                f"GRANT USAGE ON SCHEMA {schema} TO {reader}",
                f"GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {reader}",
                # ★ 导出视图每次迁移都撤掉重建：靠默认权限带上，重建后不用再授权
                f"ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA {schema} "
                f"GRANT SELECT ON TABLES TO {reader}",
            ]
        return out

    async def close_database(self, database: str) -> None:
        """不归这里管的库（系统库、别的程序的库）：不许人人都能连。没有这个库就跳过。"""
        async with self._connect() as conn:
            if await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", database):
                await conn.execute(f"REVOKE CONNECT ON DATABASE {_id(database)} FROM PUBLIC")

    # ------------------------------------------------------------ 核对

    async def inspect(self, service: str, spec: ServiceAccounts) -> list[str]:
        """现状和清单不一样的地方，一条一句话。"""
        roles = Roles(service, spec.export)
        wanted = [roles.owner, roles.migrate, roles.app, *roles.runtime]
        async with self._connect() as conn:
            rows = {
                row["rolname"]: row
                for row in await conn.fetch(
                    "SELECT rolname, rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication "
                    "OR rolbypassrls AS special, rolcanlogin, rolconnlimit "
                    "FROM pg_roles WHERE rolname = ANY($1::text[])",
                    wanted,
                )
            }
            out = [f"没有角色 {n}" for n in wanted if n not in rows]
            out += [f"{n} 有不该有的特权" for n, row in rows.items() if row["special"]]
            out += [
                f"{n} 不该能登录"
                for n in (roles.owner, roles.app)
                if n in rows and rows[n]["rolcanlogin"]
            ]
            out += [
                f"{n} 的连接上限是 {rows[n]['rolconnlimit']}，清单是 {spec.connections}"
                for n in roles.runtime
                if n in rows and rows[n]["rolconnlimit"] != spec.connections
            ]
            if not await conn.fetchval(
                "SELECT 1 FROM pg_database WHERE datname = $1", spec.database
            ):
                return [*out, f"没有库 {spec.database}"]
            if await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM pg_database d, "
                "aclexplode(coalesce(d.datacl, acldefault('d', d.datdba))) a "
                "WHERE d.datname = $1 AND a.grantee = 0 AND a.privilege_type = 'CONNECT')",
                spec.database,
            ):
                out.append(f"谁都能连 {spec.database}")
        async with self._connect(spec.database) as conn:
            foreign = len(await conn.fetch(_FOREIGN_OBJECTS, roles.owner))
            if foreign:
                out.append(f"{spec.database} 里有 {foreign} 个对象不归 {roles.owner}")
            # 角色还没建：上面已经说了，权限无从谈起
            tables = await conn.fetch(_TABLE_RIGHTS, roles.app) if roles.app in rows else []
            out += [f"{roles.app} 读写不了 {t['name']}" for t in tables if not t["usable"]]
            out += [f"{roles.app} 对 {t['name']} 的权限多了" for t in tables if t["excessive"]]
        return out

    # ------------------------------------------------------------ 口令

    async def enable(self, credential: Credential) -> None:
        """设口令、允许登录。"""
        async with self._connect() as conn:
            await conn.execute(
                f"ALTER ROLE {_id(credential.username)} LOGIN "
                f"PASSWORD {_text(scram_verifier(credential.password))}"
            )

    async def disable(self, *roles: str) -> None:
        """不许登录，旧口令作废。已经连着的不断开。"""
        if roles:
            async with self._connect() as conn:
                await conn.execute(
                    _script([f"ALTER ROLE {_id(role)} NOLOGIN PASSWORD NULL" for role in roles])
                )

    async def works(self, database: str, credential: Credential) -> bool:
        """用这个账号真的登录一次。"""
        try:
            async with self._connect(database, credential) as conn:
                await conn.fetchval("SELECT 1")
        except (
            asyncpg.InvalidPasswordError,
            asyncpg.InvalidAuthorizationSpecificationError,
            asyncpg.InsufficientPrivilegeError,
        ):
            return False
        return True

    async def connections(self, roles: Sequence[str]) -> dict[str, Connections]:
        async with self._connect() as conn:
            rows = await conn.fetch(
                "SELECT usename, count(*) AS n, array_agg(DISTINCT application_name) AS clients "
                "FROM pg_stat_activity WHERE usename = ANY($1::text[]) GROUP BY usename",
                list(roles),
            )
        found = {r["usename"]: Connections(r["n"], tuple(sorted(r["clients"]))) for r in rows}
        return {role: found.get(role, Connections(0)) for role in roles}

    async def reachable(self) -> bool:
        """管理员口令对不对。连不上（不是口令的问题）照常抛出来。"""
        try:
            async with self._connect() as conn:
                await conn.fetchval("SELECT 1")
        except asyncpg.InvalidPasswordError:
            return False
        return True

    async def set_admin_password(self, password: str) -> None:
        async with self._connect() as conn:
            me = await conn.fetchval("SELECT current_user")
            await conn.execute(f"ALTER ROLE {_id(me)} PASSWORD {_text(scram_verifier(password))}")

    async def wait_ready(self, timeout_s: float = 60) -> None:
        """刚部署时数据库可能还没起来。"""
        deadline = asyncio.get_running_loop().time() + timeout_s
        while True:
            try:
                await self.reachable()
                return
            except (OSError, asyncpg.CannotConnectNowError, TimeoutError):
                if asyncio.get_running_loop().time() > deadline:
                    raise
                await asyncio.sleep(2)
