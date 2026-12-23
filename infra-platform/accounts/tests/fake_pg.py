"""内存里的 PostgreSQL 集群：角色、库、授权、会话，刚好够 atlas_accounts 用。

代替 asyncpg.connect。认的是 postgres.py 发出来的那几种语句，没见过的直接报错，不猜。
★ 管不到的：语句在真的 PostgreSQL 里合不合法、系统表查询（_FOREIGN_OBJECTS、_TABLE_RIGHTS）写得
  对不对。这里按它们该给的结果回答。
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote, urlsplit

import asyncpg
from atlas_accounts import postgres
from atlas_accounts.scram import scram_verifier

ADMIN = "root"
PUBLIC = "PUBLIC"
READ_WRITE = {"SELECT", "INSERT", "UPDATE", "DELETE"}


@dataclass
class Role:
    login: bool = False
    special: set[str] = field(default_factory=set)
    inherit: bool = True
    limit: int = -1
    verifier: str | None = None
    groups: set[str] = field(default_factory=set)
    settings: dict[str, str] = field(default_factory=dict)
    #: 登录到某个库时自动变成谁
    becomes: dict[str, str] = field(default_factory=dict)

    def accepts(self, password: str | None) -> bool:
        if self.verifier is None or password is None:
            return False
        salt = re.match(r"SCRAM-SHA-256\$\d+:([^$]+)\$", self.verifier)
        assert salt, "口令要以 SCRAM 校验值的样子发过来，不能是明文"
        import base64

        return scram_verifier(password, salt=base64.b64decode(salt[1])) == self.verifier


@dataclass
class Table:
    owner: str
    rights: dict[str, set[str]] = field(default_factory=dict)


@dataclass
class Database:
    owner: str
    #: 新建的库谁都能连，和真的一样
    connect: set[str] = field(default_factory=lambda: {PUBLIC})
    schemas: dict[str, str] = field(default_factory=lambda: {"public": "pg_database_owner"})
    usage: dict[str, set[str]] = field(default_factory=lambda: {"public": {PUBLIC}})
    tables: dict[tuple[str, str], Table] = field(default_factory=dict)
    #: (谁建的, 哪个 schema（None = 全部）, 给谁) → 权限
    defaults: dict[tuple[str, str | None, str], set[str]] = field(default_factory=dict)


def _names(listed: str) -> list[str]:
    return [n.strip().strip('"') for n in listed.split(",")]


class Cluster:
    def __init__(self) -> None:
        self.roles = {ADMIN: Role(login=True, special={"SUPERUSER"})}
        self.databases = {"postgres": Database(ADMIN)}
        self.sessions: list[Session] = []
        self.lock = asyncio.Lock()
        self.ran: list[str] = []

    # ── 代替 asyncpg.connect

    async def connect(
        self,
        url: str,
        *,
        user: str | None = None,
        password: str | None = None,
        timeout: float | None = None,
        client: str = "",
    ) -> Session:
        parts = urlsplit(url)
        user = user or unquote(parts.username or "")
        database = parts.path.removeprefix("/")
        role = self.roles.get(user)
        if user != ADMIN:
            if role is None or not role.accepts(password):
                raise asyncpg.InvalidPasswordError(f"password authentication failed for {user}")
            if not role.login:
                raise asyncpg.InvalidAuthorizationSpecificationError(f"{user} 不能登录")
            if not self.databases[database].connect & {PUBLIC, *self.member_of(user)}:
                raise asyncpg.InsufficientPrivilegeError(f"{user} 不能连 {database}")
        session = Session(self, user, database, client)
        self.sessions.append(session)
        return session

    # ── 给用例看、用例改

    def member_of(self, role: str) -> set[str]:
        """自己和继承来的全部角色。"""
        found = {role}
        if self.roles[role].inherit:
            for group in self.roles[role].groups:
                found |= self.member_of(group)
        return found

    def rights(self, role: str, database: str, table: str, schema: str = "public") -> set[str]:
        """这个角色对这张表实际能做什么；进不了 schema 就什么都做不了。属主另写成 OWNER。"""
        db = self.databases[database]
        who = {PUBLIC, *self.member_of(role)}
        creator = db.schemas[schema]
        if creator == "pg_database_owner":  # 库归谁，它就是谁
            creator = db.owner
        if not db.usage.get(schema, set()) & who and creator not in who:
            return set()
        t = db.tables[schema, table]
        out = set().union(*(t.rights.get(w, set()) for w in who))
        return out | ({"OWNER"} if t.owner in who else set())

    def create_table(
        self, login: str, database: str, table: str, schema: str = "public", *, drop: bool = False
    ) -> None:
        """以这个账号登录后建一张表（或视图）：归登录后变成的那个角色，带上它的默认权限。"""
        db, owner = self.databases[database], self.roles[login].becomes.get(database, login)
        assert drop or (schema, table) not in db.tables
        db.tables[schema, table] = made = Table(owner)
        for (creator, where, grantee), rights in db.defaults.items():
            if creator == owner and where in (None, schema):
                made.rights.setdefault(grantee, set()).update(rights)

    # ── 语句

    def run(self, session: Session, sql: str) -> None:
        for statement in sql.split(";\n"):
            self.ran.append(statement)
            self._one(self.databases[session.database], statement)

    def _one(self, db: Database, sql: str) -> None:
        def on(pattern: str) -> tuple[str, ...] | None:
            m = re.fullmatch(pattern.replace("NAME", r'"([^"]+)"'), sql)
            return m.groups() if m else None

        if g := on(r"DO \$\$ BEGIN CREATE ROLE NAME NOLOGIN; EXCEPTION .* END \$\$"):
            self.roles.setdefault(g[0], Role())
        elif g := on(r"ALTER ROLE NAME IN DATABASE NAME SET role = '(.+)'"):
            self.roles[g[0]].becomes[g[1]] = g[2]
        elif g := on(r"ALTER ROLE NAME SET (\w+) = (\w+)"):
            self.roles[g[0]].settings[g[1]] = g[2]
        elif g := on(r"ALTER ROLE NAME (.+)"):
            self._alter_role(self.roles[g[0]], g[1])
        elif g := on(r"CREATE DATABASE NAME OWNER NAME"):
            self.databases[g[0]] = Database(g[1])
        elif g := on(r"ALTER DATABASE NAME OWNER TO NAME"):
            self.databases[g[0]].owner = g[1]
        elif g := on(r"REVOKE (?:ALL|CONNECT) ON DATABASE NAME FROM PUBLIC"):
            self.databases[g[0]].connect.discard(PUBLIC)
        elif g := on(r"GRANT CONNECT ON DATABASE NAME TO (.+)"):
            self.databases[g[0]].connect.update(_names(g[1]))
        elif g := on(r"GRANT NAME TO NAME"):
            self.roles[g[1]].groups.add(g[0])
        elif g := on(r"REVOKE NAME FROM NAME"):
            self.roles[g[1]].groups.discard(g[0])
        elif g := on(r"SET lock_timeout = '(.+)'"):
            pass
        else:
            self._inside(db, sql, on)

    def _alter_role(self, role: Role, options: str) -> None:
        for word in re.findall(r"CONNECTION LIMIT \d+|PASSWORD (?:NULL|'[^']+')|\w+", options):
            kind, _, value = word.rpartition(" ")
            if kind == "CONNECTION LIMIT":
                role.limit = int(value)
            elif kind == "PASSWORD":
                role.verifier = None if value == "NULL" else value.strip("'")
            elif word in ("LOGIN", "NOLOGIN"):
                role.login = word == "LOGIN"
            elif word in ("INHERIT", "NOINHERIT"):
                role.inherit = word == "INHERIT"
            elif word.startswith("NO"):
                role.special.discard(word.removeprefix("NO"))
            else:
                assert word in ("SUPERUSER", "CREATEDB", "CREATEROLE", "REPLICATION", "BYPASSRLS")
                role.special.add(word)

    def _inside(self, db: Database, sql: str, on: Callable[[str], tuple[str, ...] | None]) -> None:
        """一个库里面的：schema、表、默认权限。"""

        def tables(schemas: str) -> list[Table]:
            return [t for (s, _), t in db.tables.items() if s in _names(schemas)]

        if g := on(r"CREATE SCHEMA IF NOT EXISTS NAME AUTHORIZATION NAME"):
            db.schemas.setdefault(*g)
        elif g := on(r"ALTER SCHEMA NAME OWNER TO NAME"):
            db.schemas[g[0]] = g[1]
        elif g := on(r"ALTER (?:TABLE|VIEW) NAME\.NAME OWNER TO NAME"):
            db.tables[g[0], g[1]].owner = g[2]
        elif g := on(r"REVOKE ALL ON SCHEMA (.+) FROM (.+)"):
            for s in _names(g[0]):
                db.usage.setdefault(s, set()).difference_update(_names(g[1]))
        elif g := on(r"REVOKE ALL ON ALL TABLES IN SCHEMA (.+) FROM (.+)"):
            for t in tables(g[0]):
                for who in _names(g[1]):
                    t.rights.pop(who, None)
        elif g := on(r"GRANT USAGE ON SCHEMA (.+) TO NAME"):
            for s in _names(g[0]):
                db.usage.setdefault(s, set()).add(g[1])
        elif g := on(r"GRANT ([A-Z, ]+) ON ALL TABLES IN SCHEMA (.+) TO NAME"):
            for t in tables(g[1]):
                t.rights.setdefault(g[2], set()).update(_names(g[0]))
        elif g := on(
            r"ALTER DEFAULT PRIVILEGES FOR ROLE NAME(?: IN SCHEMA NAME)? "
            r"GRANT ([A-Z, ]+) ON TABLES TO NAME"
        ):
            db.defaults[g[0], g[1], g[3]] = set(_names(g[2]))
        elif not on(r".* ON (?:ALL )?SEQUENCES (?:IN SCHEMA .+ )?TO NAME"):  # 序列不单独记
            raise NotImplementedError(sql)

    def ask(self, session: Session, sql: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
        db = self.databases[session.database]
        if sql == postgres._FOREIGN_OBJECTS:
            return [
                {"sql": f'ALTER SCHEMA "{s}" OWNER TO "{args[0]}"'}
                for s, owner in db.schemas.items()
                if owner not in (args[0], "pg_database_owner")
            ] + [
                {"sql": f'ALTER TABLE "{s}"."{name}" OWNER TO "{args[0]}"'}
                for (s, name), t in db.tables.items()
                if t.owner != args[0]
            ]
        if sql == postgres._TABLE_RIGHTS:
            return [
                {
                    "name": f"{s}.{name}",
                    "usable": t.rights.get(args[0], set()) >= READ_WRITE,
                    "excessive": bool(t.rights.get(args[0], set()) - READ_WRITE),
                }
                for (s, name), t in db.tables.items()
                if s != postgres.EXPORT_SCHEMA
            ]
        if "FROM pg_roles WHERE" in sql:
            return [
                {
                    "rolname": n,
                    "special": bool(self.roles[n].special),
                    "rolcanlogin": self.roles[n].login,
                    "rolconnlimit": self.roles[n].limit,
                }
                for n in args[0]
                if n in self.roles
            ]
        if "FROM pg_auth_members" in sql:
            return [{"member": m, "grp": g} for m in args[0] for g in self.roles[m].groups]
        if "aclexplode" in sql:
            return [{"": PUBLIC in self.databases[args[0]].connect}]
        if "FROM pg_database" in sql:
            return [{"": 1}] if args[0] in self.databases else []
        if "FROM pg_namespace" in sql:
            return [{"nspname": s} for s in db.schemas if s != args[0]]
        if "FROM pg_stat_activity" in sql:
            out = []
            for role in args[0]:
                mine = [s for s in self.sessions if s.user == role]
                if mine:
                    clients = sorted({s.client for s in mine})
                    out.append({"usename": role, "n": len(mine), "clients": clients})
            return out
        if sql in ("SELECT 1", "SELECT current_user"):
            return [{"": 1 if sql == "SELECT 1" else session.user}]
        raise NotImplementedError(sql)


@dataclass(eq=False)
class Session:
    cluster: Cluster
    user: str
    database: str
    client: str
    locked: bool = False

    async def execute(self, sql: str) -> None:
        if "pg_advisory_lock" in sql:
            await self.cluster.lock.acquire()
            self.locked = True
        else:
            self.cluster.run(self, sql)

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        return self.cluster.ask(self, sql, args)

    async def fetchval(self, sql: str, *args: Any) -> Any:
        assert self in self.cluster.sessions, "连接已经断了"
        if "pg_try_advisory_lock" in sql:
            if self.cluster.lock.locked():
                return False
            await self.execute("SELECT pg_advisory_lock(0)")
            return True
        found = self.cluster.ask(self, sql, args)
        return next(iter(found[0].values())) if found else None

    async def close(self) -> None:
        self.cluster.sessions.remove(self)
        if self.locked:
            self.cluster.lock.release()
