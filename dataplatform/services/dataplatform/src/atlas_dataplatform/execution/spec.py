"""SyncJobSpec：生成一次同步的 SeaTunnel 配置。

只选导出视图里的列；条件是这一天的起止时刻，关闭了的企业的行在这里就滤掉 —— 和数行用的是同一个条件，
两边才对得上。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from atlas_dataexport import SCHEMA

from ..catalog import Column, SourceSpec
from ..catalog.reader import quote
from ..warehouse import Staging, WarehouseAccount

__all__ = ["SinkAddress", "SyncJobSpec"]

#: 一批写多少行、多大：Stream Load 一批一个事务，太小会产生很多小文件
BATCH_ROWS = 50_000
BATCH_BYTES = 64 * 1024 * 1024
FETCH_ROWS = 5_000


@dataclass(frozen=True)
class SinkAddress:
    host: str
    query_port: int
    http_port: int


#: 分析库的列类型 → 业务库那边怎么取；没列出来的原样取
_CASTS = {
    # uuid 也写成文本
    "VARCHAR(36)": "{col}::text",
    "STRING": "{col}::text",
    # 时刻一律按世界标准时间存（Pod 里 TZ=UTC，不带时区的列也按它理解）
    "DATETIME": "({col}::timestamptz AT TIME ZONE 'UTC')",
}


def _expr(column: Column) -> str:
    """业务库的列 → 能直接写进分析库的样子。"""
    col = quote(column.name)
    return f"{_CASTS.get(column.type, '{col}').format(col=col)} AS {col}"


@dataclass(frozen=True)
class SyncJobSpec:
    source: SourceSpec
    view: str
    columns: tuple[Column, ...]
    where: str
    biz_date: date
    staging: Staging
    sink: SinkAddress
    account: WarehouseAccount
    #: 配置里有哪些不能出现在日志、报错里的字
    secrets: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "secrets", (self.source.password, self.account.password))

    def query(self) -> str:
        date_column = self.staging.table.date_column
        cols = [f"DATE '{self.biz_date.isoformat()}' AS {quote(date_column)}"]
        cols += [_expr(c) for c in self.columns]
        return f"SELECT {', '.join(cols)} FROM {SCHEMA}.{quote(self.view)} WHERE {self.where}"

    def to_seatunnel(self) -> str:
        table = self.staging.table
        config: dict[str, Any] = {
            "env": {"job.mode": "BATCH", "parallelism": 1, "job.name": self.staging.name},
            "source": [
                {
                    "plugin_name": "Jdbc",
                    "url": f"jdbc:postgresql://{self.source.host}:{self.source.port}"
                    f"/{self.source.database}?readOnly=true",
                    "driver": "org.postgresql.Driver",
                    "user": self.source.account,
                    "password": self.source.password,
                    "query": self.query(),
                    "fetch_size": FETCH_ROWS,
                }
            ],
            "sink": [
                {
                    "plugin_name": "StarRocks",
                    "nodeUrls": [f"{self.sink.host}:{self.sink.http_port}"],
                    "base-url": f"jdbc:mysql://{self.sink.host}:{self.sink.query_port}/",
                    "username": self.account.account,
                    "password": self.account.password,
                    "database": table.zone.value,
                    "table": table.name,
                    "labelPrefix": f"sync_{self.staging.name}",
                    "batch_max_rows": BATCH_ROWS,
                    "batch_max_bytes": BATCH_BYTES,
                    "max_retries": 3,
                    # 表已经由平台建好、列已经对齐，不让它动表结构
                    "schema_save_mode": "ERROR_WHEN_SCHEMA_NOT_EXIST",
                    "data_save_mode": "APPEND_DATA",
                    "starrocks.config": {
                        "format": "JSON",
                        "strip_outer_array": True,
                        # ★ 只写进这一次的临时块；块被丢掉了就写不进去
                        "temporary_partitions": self.staging.name,
                    },
                }
            ],
        }
        return json.dumps(config, ensure_ascii=False)
