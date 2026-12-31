from __future__ import annotations

import asyncio
import secrets
from collections.abc import Mapping, Sequence

from ..i18n import t
from .accounts import FixedAccounts, WarehouseAccount
from .client import WarehouseClient, literal
from .model import (
    ReaderAccount,
    ReaderRole,
    WarehouseError,
    WarehouseErrorKind,
    WarehouseRole,
    Zone,
    identifier,
)

__all__ = ["ResourceGroups", "ViewReaders", "bootstrap", "join_nodes", "new_password"]

REPORT_GROUP = "rg_report"
ALERT_GROUP = "rg_alert"
PIPELINE_GROUP = "rg_pipeline"
FRESHNESS_TABLE = "data_freshness"

ACCOUNT_NAMES = {
    WarehouseRole.SYNC: "dp_sync",
    WarehouseRole.TRANSFORM: "dp_transform",
    WarehouseRole.ADMIN: "dp_admin",
}
_NO_FILES = r"(?is).*\bfiles\b.*"


def new_password() -> str:
    return secrets.token_urlsafe(24)


class ResourceGroups:
    def __init__(self, client: WarehouseClient) -> None:
        self._db = client

    async def ensure(
        self,
        *,
        report_cores: int,
        pipeline_percent: int,
        alert_percent: int,
        query_mem_mb: int,
        query_cpu_s: int,
    ) -> None:
        most = {
            "big_query_mem_limit": query_mem_mb * 1024 * 1024,
            "big_query_cpu_second_limit": query_cpu_s,
        }
        report = _properties(
            cpu_weight_percent=0 if report_cores else 100,
            exclusive_cpu_cores=report_cores,
            **most,
        )
        alert = _properties(cpu_weight_percent=alert_percent, **most)
        pipeline = _properties(cpu_weight_percent=pipeline_percent)
        members = ", ".join(
            f"(user = '{ACCOUNT_NAMES[role]}')"
            for role in (WarehouseRole.SYNC, WarehouseRole.TRANSFORM)
        )
        await self._db.execute(
            WarehouseRole.ADMIN,
            *(f"CREATE ROLE IF NOT EXISTS `{role.value}`" for role in ReaderRole),
            f"CREATE RESOURCE GROUP IF NOT EXISTS `{REPORT_GROUP}` "
            f"TO (role = '{ReaderRole.REPORT.value}') WITH ({report}, 'mem_limit' = '80%')",
            f"ALTER RESOURCE GROUP `{REPORT_GROUP}` WITH ({report})",
            f"CREATE RESOURCE GROUP IF NOT EXISTS `{ALERT_GROUP}` "
            f"TO (role = '{ReaderRole.ALERT.value}') WITH ({alert}, 'mem_limit' = '20%')",
            f"ALTER RESOURCE GROUP `{ALERT_GROUP}` WITH ({alert})",
            f"CREATE RESOURCE GROUP IF NOT EXISTS `{PIPELINE_GROUP}` TO {members} "
            f"WITH ({pipeline}, 'mem_limit' = '100%')",
            f"ALTER RESOURCE GROUP `{PIPELINE_GROUP}` WITH ({pipeline})",
            "ADMIN SET FRONTEND CONFIG ('enable_sql_blacklist' = 'true')",
        )


class ViewReaders:
    def __init__(self, client: WarehouseClient, databases: Sequence[str]) -> None:
        self._db = client
        self._databases = [identifier(d) for d in databases]
        self._applied: dict[ReaderRole, ReaderAccount] = {}

    async def ensure(self, readers: Sequence[ReaderAccount]) -> None:
        # 逐个：报表和告警两个账号，改过才重设
        for reader in readers:
            if self._applied.get(reader.role) == reader:
                continue
            who, pwd, role = reader.role.account, literal(reader.password), reader.role.value
            await self._db.execute(
                WarehouseRole.ADMIN,
                *(f"CREATE DATABASE IF NOT EXISTS `{d}`" for d in self._databases),
                f"CREATE USER IF NOT EXISTS '{who}' IDENTIFIED BY {pwd}",
                f"ALTER USER '{who}' IDENTIFIED BY {pwd}",
                *(
                    f"GRANT SELECT ON ALL VIEWS IN DATABASE `{d}` TO USER '{who}'"
                    for d in self._databases
                ),
                f"GRANT `{role}` TO USER '{who}'",
                f"SET DEFAULT ROLE `{role}` TO '{who}'",
                f"ALTER USER '{who}' SET PROPERTIES "
                f"('max_user_connections' = '{int(reader.max_connections)}')",
            )
            self._applied[reader.role] = reader


def _properties(**values: int) -> str:
    return ", ".join(f"'{k}' = '{int(v)}'" for k, v in values.items())


def _grants(role: WarehouseRole) -> list[str]:
    who = ACCOUNT_NAMES[role]
    if role is WarehouseRole.ADMIN:
        return [
            f"GRANT db_admin, user_admin TO USER '{who}'",
            f"SET DEFAULT ROLE db_admin, user_admin TO '{who}'",
            f"GRANT CREATE RESOURCE GROUP, BLACKLIST, OPERATE ON SYSTEM TO USER '{who}'",
            f"GRANT ALTER, DROP ON ALL RESOURCE GROUPS TO USER '{who}'",
        ]
    own = Zone.RAW if role is WarehouseRole.SYNC else Zone.MODELED
    out = [
        f"GRANT CREATE TABLE ON DATABASE `{own.value}` TO USER '{who}'",
        f"GRANT ALL ON ALL TABLES IN DATABASE `{own.value}` TO USER '{who}'",
    ]
    if role is WarehouseRole.TRANSFORM:
        out.append(f"GRANT SELECT ON ALL TABLES IN DATABASE `{Zone.RAW.value}` TO USER '{who}'")
    return out


async def join_nodes(
    host: str, port: int, root_password: str, nodes: Sequence[str], *, timeout_s: float = 180
) -> list[str]:
    client = await _as_root(host, port, root_password, timeout_s=timeout_s)
    try:
        rows = await client.query(WarehouseRole.ADMIN, "SHOW COMPUTE NODES")
        known = {f"{r['IP']}:{r['HeartbeatPort']}" for r in rows}
        new = [n for n in nodes if n not in known]
        await client.execute(
            WarehouseRole.ADMIN, *(f"ALTER SYSTEM ADD COMPUTE NODE {literal(n)}" for n in new)
        )
        await _wait_ready(client, timeout_s=timeout_s)
        return new
    finally:
        await client.aclose()


async def _wait_ready(client: WarehouseClient, *, timeout_s: float) -> None:
    loop = asyncio.get_running_loop()
    until = loop.time() + timeout_s
    while True:
        try:
            if await client.scalar(
                WarehouseRole.ADMIN, "SELECT COUNT(*) FROM information_schema.be_configs"
            ):
                return
        except WarehouseError as exc:
            if exc.kind is WarehouseErrorKind.AUTH:
                raise
        if loop.time() > until:
            raise WarehouseError(WarehouseErrorKind.UNREACHABLE, t("warehouse.computeFailed"))
        await asyncio.sleep(2)


async def bootstrap(
    host: str, port: int, root_password: str
) -> Mapping[WarehouseRole, WarehouseAccount]:
    accounts = {r: WarehouseAccount(n, new_password()) for r, n in ACCOUNT_NAMES.items()}
    client = await _as_root(host, port, root_password)
    try:
        statements = [
            f"CREATE DATABASE IF NOT EXISTS `{Zone.RAW.value}`",
            f"CREATE DATABASE IF NOT EXISTS `{Zone.MODELED.value}`",
            *(f"CREATE ROLE IF NOT EXISTS `{role.value}`" for role in ReaderRole),
        ]
        for role, who in accounts.items():
            pwd = literal(who.password)
            statements += [
                f"CREATE USER IF NOT EXISTS '{who.account}' IDENTIFIED BY {pwd}",
                f"ALTER USER '{who.account}' IDENTIFIED BY {pwd}",
                *_grants(role),
            ]
        statements += [
            f"CREATE TABLE IF NOT EXISTS `{Zone.MODELED.value}`.`{FRESHNESS_TABLE}` ("
            "`table_name` VARCHAR(128) NOT NULL COMMENT '表名', "
            "`table_title` VARCHAR(512) NULL COMMENT '表中文名', "
            "`biz_date` DATE NULL COMMENT '数据日期', "
            "`released_at` DATETIME NULL COMMENT '发布时间') "
            "PRIMARY KEY(`table_name`) COMMENT '数据更新情况' "
            "DISTRIBUTED BY HASH(`table_name`) BUCKETS 1",
        ]
        await client.execute(WarehouseRole.ADMIN, *statements)
        rules = await client.query(WarehouseRole.ADMIN, "SHOW SQLBLACKLIST")
        if _NO_FILES not in {str(v) for r in rules for v in r.values()}:
            await client.execute(WarehouseRole.ADMIN, f"ADD SQLBLACKLIST {literal(_NO_FILES)}")
    finally:
        await client.aclose()
    return accounts


async def _as_root(host: str, port: int, password: str, *, timeout_s: float = 0) -> WarehouseClient:
    def client(pwd: str) -> WarehouseClient:
        return WarehouseClient(
            host, port, FixedAccounts({WarehouseRole.ADMIN: WarehouseAccount("root", pwd)})
        )

    loop = asyncio.get_running_loop()
    until = loop.time() + timeout_s
    while True:
        db = client(password)
        try:
            await db.scalar(WarehouseRole.ADMIN, "SELECT 1")
            return db
        except WarehouseError as exc:
            await db.aclose()
            if exc.kind is WarehouseErrorKind.AUTH:
                break
            if exc.kind is not WarehouseErrorKind.UNREACHABLE or loop.time() > until:
                raise
        await asyncio.sleep(2)
    fresh = client("")
    try:
        await fresh.execute(
            WarehouseRole.ADMIN, f"ALTER USER 'root' IDENTIFIED BY {literal(password)}"
        )
    finally:
        await fresh.aclose()
    return client(password)
