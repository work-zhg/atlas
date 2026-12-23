"""导出清单（data-platform-design.html 第 3 节）：业务系统和数据平台之间的约定。

业务系统不让数据平台读内部表，只在自己的库里开一组导出视图（schema「export」），再放一份清单
（export.manifest），写明每张视图的主键、怎么读、源里的行没了怎么算。数据平台照清单自动建同步。

    EXPORTS = (
        ExportView(
            name="model_call", title="模型调用记录", description="……",
            source="gw_model_call",
            primary_key=("call_uuid",),
            read_mode=ReadMode.APPEND, time_column="started_at", on_missing=OnMissing.KEEP,
            columns=(ExportColumn("cost", "费用", unit="元"), …),
        ),
    )

    run_migrations(context, connection, EXPORTS)   # 业务系统的 migrations/env.py：迁移前后撤、建
    check(connection, EXPORTS)                     # 业务系统的测试里：清单里写的视图和列都在

★ 只加不改：可以加列、加视图。改名、改含义、删列会让下游算错，先加新的，新旧一起放一段时间。
★ 每张视图都要有 tenant_uuid：没有企业编号的数据分不出是谁的，不能导出。
★ 不放内容和机密：对话原文、提示词、密钥、令牌、手机号、邮箱。没放进视图的列，数据平台读不到。
★ 列的中文名和单位写成视图列的注释「费用（元）」，一路带到报表平台当字段的显示名。
"""

from .contract import (
    MANIFEST,
    SCHEMA,
    TENANT_COLUMN,
    ExportColumn,
    ExportView,
    OnMissing,
    ReadMode,
    column_comment,
    split_comment,
)
from .publish import check, drop, publish, run_migrations

__all__ = [
    "MANIFEST",
    "SCHEMA",
    "TENANT_COLUMN",
    "ExportColumn",
    "ExportView",
    "OnMissing",
    "ReadMode",
    "check",
    "column_comment",
    "drop",
    "publish",
    "run_migrations",
    "split_comment",
]
