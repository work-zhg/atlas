"""角色、资源组，和装好分析库之后的第一次初始化（bootstrap）。

    ods 库   同步账号管（建表、写、换块）
    dw 库    加工账号管；它还能读 ods
    管理账号 建企业的库、视图、账号，删企业的行，对资源组

★ 不许读外部文件：FILES() 能直接读对象存储甚至计算节点的本地文件，不看表权限。两道：
  入口节点的 core-site.xml 把本地文件系统关掉（deploy/local/60-starrocks.yaml），这里再加一条
  语句黑名单。
★ 计算节点由这里登记，不让它自己登记：官方镜像的入口脚本要拿 root 密码去登记，密码就进了计算节点
  的环境变量；计算节点是真正执行查询的地方，不该有它。
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Mapping, Sequence

from .accounts import FixedAccounts, WarehouseAccount
from .client import WarehouseClient, literal
from .model import WarehouseError, WarehouseErrorKind, WarehouseRole, Zone

__all__ = ["READER_ROLE", "ResourceGroups", "bootstrap", "join_nodes", "new_password"]

#: 全部企业只读账号共有的角色：只用来归到报表资源组，本身没有任何权限
READER_ROLE = "report_reader"
REPORT_GROUP = "rg_report"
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
    """报表和加工用同一批计算节点，各一个资源组，报表单条查询有上限。计算节点核多时给报表留几个
    专用的核，加工再重也占不走，报表闲着时借给加工；核少时按权重分，两边都忙时报表拿大头。
    定时对一遍（wiring.WarehouseSettingsJob）：运营中心改了上限、入口节点重启过，几分钟内就对上。

    ★ 权重写百分比（占节点核数的几成），不写绝对值：绝对值不许超过核数，换台小机器就建不出来。
    ★ 加工要有自己的组：没归组的查询用自带的默认组，权重是满的，报表就拿不到大头。"""

    def __init__(self, client: WarehouseClient) -> None:
        self._db = client

    async def ensure(
        self, *, report_cores: int, pipeline_percent: int, query_mem_mb: int, query_cpu_s: int
    ) -> None:
        """report_cores：报表专用几个核，要比计算节点的核数少至少一个；0 = 不专用，按权重分：
        报表 100，加工 pipeline_percent。"""
        report = _properties(
            # 两样只能有一样不是 0
            cpu_weight_percent=0 if report_cores else 100,
            exclusive_cpu_cores=report_cores,
            big_query_mem_limit=query_mem_mb * 1024 * 1024,
            big_query_cpu_second_limit=query_cpu_s,
        )
        pipeline = _properties(cpu_weight_percent=pipeline_percent)
        members = ", ".join(
            f"(user = '{ACCOUNT_NAMES[role]}')"
            for role in (WarehouseRole.SYNC, WarehouseRole.TRANSFORM)
        )
        await self._db.execute(
            WarehouseRole.ADMIN,
            f"CREATE RESOURCE GROUP IF NOT EXISTS `{REPORT_GROUP}` TO (role = '{READER_ROLE}') "
            f"WITH ({report}, 'mem_limit' = '80%')",
            f"ALTER RESOURCE GROUP `{REPORT_GROUP}` WITH ({report})",
            f"CREATE RESOURCE GROUP IF NOT EXISTS `{PIPELINE_GROUP}` TO {members} "
            f"WITH ({pipeline}, 'mem_limit' = '100%')",
            f"ALTER RESOURCE GROUP `{PIPELINE_GROUP}` WITH ({pipeline})",
            # 入口节点重启会回到配置文件里的值，每次再设一遍
            "ADMIN SET FRONTEND CONFIG ('enable_sql_blacklist' = 'true')",
        )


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
    """把还没登记的计算节点（主机名:心跳端口）登记进去，等到至少有一个能干活。返回新登记的。

    root 刚装好时没有密码，这里先改掉。加计算节点之后再跑一次就行。
    """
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
    """等计算节点注册上来（bootstrap 用）：入口节点先起来，这时建表会失败。"""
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
            raise WarehouseError(WarehouseErrorKind.UNREACHABLE, "分析库的计算节点一直没有起来")
        await asyncio.sleep(2)


async def bootstrap(
    host: str, port: int, root_password: str
) -> Mapping[WarehouseRole, WarehouseAccount]:
    """建两个库、三个平台账号、只读角色、语句黑名单（重复跑没有坏处：账号的密码会换成新的）。

    返回三个账号，由调用方加密存起来。
    """
    accounts = {r: WarehouseAccount(n, new_password()) for r, n in ACCOUNT_NAMES.items()}
    client = await _as_root(host, port, root_password)
    try:
        statements = [
            f"CREATE DATABASE IF NOT EXISTS `{Zone.RAW.value}`",
            f"CREATE DATABASE IF NOT EXISTS `{Zone.MODELED.value}`",
            f"CREATE ROLE IF NOT EXISTS `{READER_ROLE}`",
        ]
        for role, who in accounts.items():
            pwd = literal(who.password)
            statements += [
                f"CREATE USER IF NOT EXISTS '{who.account}' IDENTIFIED BY {pwd}",
                f"ALTER USER '{who.account}' IDENTIFIED BY {pwd}",
                *_grants(role),
            ]
        statements += [
            # ★ 按主键覆盖的一张小表：各企业发布库里都有它的视图，报表上看得到数据到哪一天
            f"CREATE TABLE IF NOT EXISTS `{Zone.MODELED.value}`.`{FRESHNESS_TABLE}` ("
            "`table_name` VARCHAR(128) NOT NULL COMMENT '表名', "
            "`table_title` VARCHAR(512) NULL COMMENT '表的中文名', "
            "`biz_date` DATE NULL COMMENT '数据到哪一天', "
            "`released_at` DATETIME NULL COMMENT '什么时候发布的') "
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
    """timeout_s：入口节点刚起来时还连不上，等多久。"""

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
                break  # 还是刚装好的样子：没有密码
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
