"""分析库领域：企业添加的、平台提供的数据库连接——测试、读表结构、按库类型的写法、在库上只读执行一条查询。

库里的数据是谁写的，这个领域不知道。不依赖别的领域；「还有没有数据集在用」经扩展点
ConnectionUsage 由数据集领域回答。
"""

from .dialects import (
    GRAINS,
    ColumnInfo,
    DbError,
    DbErrorKind,
    Dialect,
    DorisDialect,
    Driver,
    PostgresDialect,
    PrometheusDriver,
    PromSession,
    Rows,
    Series,
    SqlWriter,
    StarRocksDialect,
    TableInfo,
    default_drivers,
    label_from_comment,
)
from .guard import AddressGuard, UnresolvableAddress, UnsafeAddress
from .model import (
    DEFAULT_PORT,
    KIND_TEXT,
    Connection,
    ConnectionSpec,
    ConnSource,
    ConnStatus,
    DbKind,
    QueryLimits,
    SslMode,
)
from .runner import QueryRunner
from .service import ConnectionDraft, ConnectionService, ConnectionUsage
from .slots import Busy, QuerySlots
from .tester import ConnectionTester, TestFailure, TestReport

__all__ = [
    "DEFAULT_PORT",
    "GRAINS",
    "KIND_TEXT",
    "AddressGuard",
    "Busy",
    "ColumnInfo",
    "ConnSource",
    "ConnStatus",
    "Connection",
    "ConnectionDraft",
    "ConnectionService",
    "ConnectionSpec",
    "ConnectionTester",
    "ConnectionUsage",
    "DbError",
    "DbErrorKind",
    "DbKind",
    "Dialect",
    "DorisDialect",
    "Driver",
    "PostgresDialect",
    "PromSession",
    "PrometheusDriver",
    "QueryLimits",
    "QueryRunner",
    "QuerySlots",
    "Rows",
    "Series",
    "SqlWriter",
    "SslMode",
    "StarRocksDialect",
    "TableInfo",
    "TestFailure",
    "TestReport",
    "UnresolvableAddress",
    "UnsafeAddress",
    "default_drivers",
    "label_from_comment",
]
