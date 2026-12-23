"""真的 SeaTunnel 照平台生成的配置，把业务库的一天写进 StarRocks 的临时块。

要一个测试用的 StarRocks 容器（conftest.py 开头写了怎么起），还要同步镜像：

    docker build -f docker/seatunnel/Dockerfile -t atlas-seatunnel:2.3.13 docker/seatunnel

缺一样就跳过。SeaTunnel 容器和 StarRocks 容器共用网络：入口节点会把导入转到计算节点登记的地址
（127.0.0.1），在同一个网络里才连得上。
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from atlas_dataplatform.catalog import Column
from atlas_dataplatform.catalog.reader import scope
from atlas_dataplatform.execution.spec import SinkAddress, SyncJobSpec
from atlas_dataplatform.warehouse import (
    FixedAccounts,
    Slice,
    Staging,
    StarRocksWarehouse,
    TableSpec,
    WarehouseRole,
    Zone,
)
from atlas_dataplatform.warehouse.client import WarehouseClient
from atlas_dataplatform.warehouse.roles import bootstrap
from business import Business
from conftest import SR_ROOT_PASSWORD, starrocks_address
from fakes import beijing
from world import D

IMAGE = os.environ.get("ATLAS_TEST_SEATUNNEL", "atlas-seatunnel:2.3.13")


def _starrocks_container() -> str | None:
    """测试用的 StarRocks 是哪个容器：发布了测试端口的那个。"""
    if shutil.which("docker") is None:
        return None
    if subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode:
        return None
    port = starrocks_address()[1]
    found = subprocess.run(
        ["docker", "ps", "-q", "--filter", f"publish={port}"], capture_output=True, text=True
    )
    return found.stdout.strip() or None


CONTAINER = _starrocks_container()
pytestmark = [
    pytest.mark.starrocks,
    pytest.mark.skipif(CONTAINER is None, reason=f"没有镜像 {IMAGE} 或测试用的 StarRocks 容器"),
]

COLUMNS = (
    Column("tenant_uuid", "VARCHAR(36)", "企业编号"),
    Column("call_uuid", "VARCHAR(36)", "调用编号"),
    Column("started_at", "DATETIME", "开始时间"),
    Column("session_key", "STRING", "会话编号"),
    Column("model", "STRING", "模型"),
    Column("first_content_ms", "BIGINT", "首字耗时", "毫秒"),
    Column("cost", "DECIMAL(38,6)", "费用", "元"),
)
TABLE = TableSpec(
    zone=Zone.RAW,
    name="t_seatunnel",
    comment="同步（测试）",
    date_column="biz_date",
    columns=(
        replace(COLUMNS[0], name="biz_date", type="DATE").spec(),
        *(c.spec() for c in COLUMNS),
    ),
)


async def _run(spec: SyncJobSpec, tmp_path: Path) -> tuple[int, str]:
    config = tmp_path / "job.json"
    config.write_text(spec.to_seatunnel())
    config.chmod(0o644)
    process = await asyncio.create_subprocess_exec(
        "docker", "run", "--rm", "--network", f"container:{CONTAINER}", "--read-only",
        "--tmpfs", "/tmp", "-v", f"{config}:/etc/atlas-sync/job.json:ro", IMAGE,
        "--config", "/etc/atlas-sync/job.json", "-m", "local",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )  # fmt: skip
    out, _ = await process.communicate()
    return process.returncode or 0, out.decode(errors="replace")


async def test_writes_one_day_into_the_staging_partition(
    business: Business, tmp_path: Path
) -> None:
    accounts = dict(await bootstrap(*starrocks_address(), SR_ROOT_PASSWORD))
    client = WarehouseClient(*starrocks_address(), FixedAccounts(accounts))
    warehouse = StarRocksWarehouse(client)
    tenant, closed = uuid4(), uuid4()
    full, empty = uuid4(), uuid4()
    await business.call(
        beijing("2026-12-22 00:00"), tenant_uuid=tenant, call_uuid=full, cost="0.000001",
        session_key='带"引号"、逗号,换行\n和\t制表', model="通义千问\\3", first_content_ms=123,
    )  # fmt: skip
    await business.call(
        beijing("2026-12-22 23:59"), tenant_uuid=tenant, call_uuid=empty,
        cost="123456789012.123456", first_content_ms=None, session_key=None,
    )  # fmt: skip
    # 不该搬的：别的日子、关闭了的企业
    await business.call(beijing("2026-12-23 00:00"), tenant_uuid=tenant, call_uuid=uuid4())
    await business.call(beijing("2026-12-22 08:00"), tenant_uuid=closed, call_uuid=uuid4())

    staging = Staging(TABLE, D, f"tp_{uuid4().hex}_a1")
    spec = SyncJobSpec(
        source=replace(business.spec, host="host.docker.internal"),
        view="model_call",
        columns=COLUMNS,
        where=scope(
            "started_at", beijing("2026-12-22 00:00"), beijing("2026-12-23 00:00"), [closed]
        ),
        biz_date=D,
        staging=staging,
        sink=SinkAddress("127.0.0.1", 9030, 8030),
        account=accounts[WarehouseRole.SYNC],
    )
    try:
        await client.execute(WarehouseRole.ADMIN, f"DROP TABLE IF EXISTS {TABLE.ref} FORCE")
        await warehouse.ensure(TABLE)
        await warehouse.add_temp(staging)
        code, log = await _run(spec, tmp_path)
        assert code == 0, log[-3000:]
        # 逐个：两边的密码都不能出现在日志里
        for secret in spec.secrets:
            assert secret not in log
        assert await warehouse.rows(staging.slice) == 2
        assert await warehouse.rows(Slice(TABLE, D)) == 0, "换上去之前正式的那一天没有动"
        rows = {
            r["call_uuid"]: r
            for r in await client.query(WarehouseRole.ADMIN, f"SELECT * FROM {staging.slice.ref}")
        }
        one, two = rows[str(full)], rows[str(empty)]
        assert str(one["biz_date"]) == "2026-12-22"
        assert str(one["started_at"]) == "2026-12-21 16:00:00", "时刻按世界标准时间存"
        assert one["session_key"] == '带"引号"、逗号,换行\n和\t制表'
        assert (one["model"], one["first_content_ms"]) == ("通义千问\\3", 123)
        assert one["cost"] == Decimal("0.000001")
        assert (two["session_key"], two["first_content_ms"]) == (None, None)
        assert two["cost"] == Decimal("123456789012.123456")

        # 块被新的一次尝试丢掉以后，迟到的写不进去，任务以失败退出
        await warehouse.drop_temp(staging)
        code, log = await _run(spec, tmp_path)
        assert code != 0, log[-3000:]
        assert await warehouse.rows(Slice(TABLE, D)) == 0
    finally:
        await client.execute(WarehouseRole.ADMIN, f"DROP TABLE IF EXISTS {TABLE.ref} FORCE")
        await client.aclose()
