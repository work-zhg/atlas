"""分析库访问（c4-model/dataplatform/code-warehouse.html）：给 StarRocks 发语句的唯一入口。

别的领域说「给这张表开一个 12-22 的临时块」「把它换上去」，这里翻译成 StarRocks 的语句。
换版本、换写法只改这里。
"""

from .accounts import AccountStore, FixedAccounts, WarehouseAccount
from .model import (
    ColumnSpec,
    LoadState,
    LoadStatus,
    ReaderLimits,
    Slice,
    Span,
    Staging,
    TableSpec,
    ViewSpec,
    WarehouseError,
    WarehouseErrorKind,
    WarehouseRole,
    Zone,
)
from .ports import (
    Warehouse,
    WarehouseLoads,
    WarehouseOutlets,
    WarehousePartitions,
    WarehouseTables,
)
from .starrocks import StarRocksWarehouse

__all__ = [
    "AccountStore",
    "ColumnSpec",
    "FixedAccounts",
    "LoadState",
    "LoadStatus",
    "ReaderLimits",
    "Slice",
    "Span",
    "Staging",
    "StarRocksWarehouse",
    "TableSpec",
    "ViewSpec",
    "Warehouse",
    "WarehouseAccount",
    "WarehouseError",
    "WarehouseErrorKind",
    "WarehouseLoads",
    "WarehouseOutlets",
    "WarehousePartitions",
    "WarehouseRole",
    "WarehouseTables",
    "Zone",
]
