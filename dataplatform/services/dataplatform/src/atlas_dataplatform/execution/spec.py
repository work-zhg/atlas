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

BATCH_ROWS = 50_000
BATCH_BYTES = 64 * 1024 * 1024
FETCH_ROWS = 5_000


@dataclass(frozen=True)
class SinkAddress:
    host: str
    query_port: int
    http_port: int


_CASTS = {
    "VARCHAR(36)": "{col}::text",
    "STRING": "{col}::text",
    "DATETIME": "({col}::timestamptz AT TIME ZONE 'UTC')",
}


def _expr(column: Column) -> str:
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
                    "schema_save_mode": "ERROR_WHEN_SCHEMA_NOT_EXIST",
                    "data_save_mode": "APPEND_DATA",
                    "starrocks.config": {
                        "format": "JSON",
                        "strip_outer_array": True,
                        "temporary_partitions": self.staging.name,
                    },
                }
            ],
        }
        return json.dumps(config, ensure_ascii=False)
