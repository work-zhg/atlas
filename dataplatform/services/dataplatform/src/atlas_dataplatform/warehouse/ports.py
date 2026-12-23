"""对外接口，按用途分成四个：用的人不同，权限也不同。每个接口固定用一个账号。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from .model import LoadStatus, ReaderLimits, Slice, Staging, TableSpec, ViewSpec, Zone

__all__ = [
    "Warehouse",
    "WarehouseLoads",
    "WarehouseOutlets",
    "WarehousePartitions",
    "WarehouseTables",
]


class WarehouseTables(Protocol):
    """建表、加列。只加不删：删列、改类型一律新建一张表。"""

    async def ensure(self, table: TableSpec) -> None: ...


class WarehousePartitions(Protocol):
    """临时块和日期块，以及检查用的数行、加总、查重。"""

    async def add_temp(self, staging: Staging) -> None:
        """开一个空的临时块。同一段日期只能有一个：这张表上别的临时块先丢掉。"""

    async def replace(self, staging: Staging) -> None:
        """用临时块整个换掉那一天。"""

    async def exists(self, staging: Staging) -> bool: ...

    async def drop_temp(self, staging: Staging) -> None: ...

    async def temps(self, table: TableSpec) -> list[str]: ...

    async def drop_temps(self, table: TableSpec, names: Sequence[str]) -> None: ...

    async def drop_dates(self, table: TableSpec, dates: Sequence[date]) -> None: ...

    async def rows(self, piece: Slice) -> int: ...

    async def total(self, piece: Slice, column: str) -> Decimal: ...

    async def missing(self, piece: Slice, columns: Sequence[str]) -> int:
        """这几列里有空的行数。"""

    async def duplicates(self, piece: Slice, key: Sequence[str]) -> int:
        """主键重复的组数。"""


class WarehouseLoads(Protocol):
    """写入类语句，都带标签：同一个标签 StarRocks 只认一次，重复发不会算两遍。"""

    async def insert(self, staging: Staging, select: str, label: str) -> None:
        """INSERT INTO 临时块 SELECT …，算完才返回。"""

    async def copy(self, source: Slice, target: Staging, label: str) -> None:
        """把同一张表另一天的那一块复制进临时块，业务日期改成临时块的那天。"""

    async def upsert(
        self, table: str, columns: Sequence[str], rows: Sequence[Sequence[object]]
    ) -> None:
        """写平台自己的小表（按主键覆盖），如「数据更新情况」。"""

    async def status(self, label: str) -> LoadStatus: ...

    async def kill(self, zone: Zone, label: str) -> None:
        """停掉写这个库的、带这个标签的语句。已经结束了也算成功。"""


class WarehouseOutlets(Protocol):
    """企业的库、视图、只读账号。用管理账号。"""

    async def create_database(self, database: str) -> None: ...

    async def drop_database(self, database: str) -> None: ...

    async def replace_views(self, database: str, views: Sequence[ViewSpec]) -> None:
        """让库里正好是这几张视图。"""

    async def upsert_reader(
        self, account: str, password: str, database: str, limits: ReaderLimits
    ) -> None: ...

    async def drop_reader(self, account: str) -> None: ...

    async def delete_tenant_rows(self, table: TableSpec, tenant_uuid: UUID) -> None: ...


class Warehouse(WarehouseTables, WarehousePartitions, WarehouseLoads, WarehouseOutlets, Protocol):
    async def aclose(self) -> None: ...
