"""给 SeaTunnel 的配置：读业务库的哪些行、每一列怎么取，写进分析库的哪一块。

不跑 SeaTunnel：读的那条查询由业务库的替身算（business.select），写的那一头看配置本身。
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from atlas_dataplatform.catalog import Column
from atlas_dataplatform.catalog.reader import scope
from atlas_dataplatform.execution.spec import SinkAddress, SyncJobSpec
from atlas_dataplatform.warehouse import Staging, TableSpec, WarehouseAccount, Zone
from business import Business
from fakes import beijing
from world import D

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


def _spec(business: Business, *closed: UUID) -> SyncJobSpec:
    return SyncJobSpec(
        source=business.spec,
        view="model_call",
        columns=COLUMNS,
        where=scope("started_at", beijing("2026-12-22 00:00"), beijing("2026-12-23 00:00"), closed),
        biz_date=D,
        staging=Staging(TABLE, D, "tp_1_a1"),
        sink=SinkAddress("sr.test", 9030, 8030),
        account=WarehouseAccount("dp_sync", "sync-pw-1"),
    )


def _config(spec: SyncJobSpec) -> tuple[dict[str, Any], dict[str, Any]]:
    config = json.loads(spec.to_seatunnel())
    (source,), (sink,) = config["source"], config["sink"]
    return source, sink


def test_reads_exactly_one_day(business: Business) -> None:
    tenant, closed = uuid4(), uuid4()
    full, empty = uuid4(), uuid4()
    business.call(
        beijing("2026-12-22 00:00"), tenant_uuid=tenant, call_uuid=full, cost="0.000001",
        session_key='带"引号"、逗号,换行\n和\t制表', model="通义千问\\3", first_content_ms=123,
    )  # fmt: skip
    business.call(
        beijing("2026-12-22 23:59"), tenant_uuid=tenant, call_uuid=empty,
        cost="123456789012.123456", first_content_ms=None, session_key=None,
    )  # fmt: skip
    # 不该搬的：别的日子、关闭了的企业
    business.call(beijing("2026-12-23 00:00"), tenant_uuid=tenant, call_uuid=uuid4())
    business.call(beijing("2026-12-22 08:00"), tenant_uuid=closed, call_uuid=uuid4())

    source, _ = _config(_spec(business, closed))
    one, two = business.select(source["query"])
    assert list(one) == TABLE.column_names, "列名和临时块的列一样，次序也一样"
    assert one == {
        "biz_date": D,
        "tenant_uuid": str(tenant),
        "call_uuid": str(full),
        # 时刻按世界标准时间存
        "started_at": datetime(2026, 12, 21, 16),
        "session_key": '带"引号"、逗号,换行\n和\t制表',
        "model": "通义千问\\3",
        "first_content_ms": 123,
        "cost": Decimal("0.000001"),
    }
    assert two["call_uuid"] == str(empty)
    assert (two["session_key"], two["first_content_ms"]) == (None, None)
    assert two["cost"] == Decimal("123456789012.123456")


def test_reads_read_only_with_the_export_account(business: Business) -> None:
    source, _ = _config(_spec(business))
    assert source["url"] == "jdbc:postgresql://business.test:5432/modelgateway?readOnly=true"
    assert (source["user"], source["password"]) == (business.spec.account, business.spec.password)


def test_writes_only_into_the_staging_partition(business: Business) -> None:
    _, sink = _config(_spec(business))
    assert (sink["database"], sink["table"]) == ("ods", "t_seatunnel")
    assert sink["nodeUrls"] == ["sr.test:8030"]
    assert sink["base-url"] == "jdbc:mysql://sr.test:9030/"
    # ★ 块被新的一次尝试丢掉以后，StarRocks 不收写进它的数据
    assert sink["starrocks.config"]["temporary_partitions"] == "tp_1_a1"
    assert (sink["schema_save_mode"], sink["data_save_mode"]) == (
        "ERROR_WHEN_SCHEMA_NOT_EXIST",
        "APPEND_DATA",
    )


def test_both_passwords_are_marked_secret(business: Business) -> None:
    assert set(_spec(business).secrets) == {business.spec.password, "sync-pw-1"}
