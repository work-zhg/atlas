"""给数据平台的导出视图（c4-model/dataplatform/code-catalog.html）：调用记录、API Key 是谁的。

视图在每次迁移时照这里重建（migrations/env.py），改了声明重新部署就生效。
★ 只加不改：改名、改含义、删列会让下游算错。新旧一起放一段时间。
★ 不放：Key 原文、摘要、末几位；每次尝试的上游账号；单价快照。
"""

from __future__ import annotations

from atlas_dataexport import ExportColumn as C
from atlas_dataexport import ExportView, OnMissing, ReadMode

from .shared.kernel import ErrorCategory

__all__ = ["EXPORTS"]

#: 类别 → 中文名；没登记过名字的原样给代码
_ERROR_NAME = (
    "CASE error_category "
    + " ".join(f"WHEN '{c.value}' THEN '{c.label}'" for c in ErrorCategory)
    + " ELSE error_category END"
)

EXPORTS = (
    ExportView(
        name="model_call",
        title="模型调用",
        description="每调用一次模型一行，写进去就不改。网关只留最近几个月，到期按月清掉。",
        source="gw_model_call",
        columns=(
            C("tenant_uuid", "企业编号"),
            C("call_uuid", "调用编号"),
            C("started_at", "开始时间"),
            C("key_uuid", "Key 编号"),
            C("session_key", "会话编号"),
            C("model", "模型"),
            C("status", "结果"),
            C("error_category", "失败原因代码"),
            C("error_name", "失败原因", expr=_ERROR_NAME),
            C("first_content_ms", "首字耗时", "毫秒"),
            C("duration_ms", "总耗时", "毫秒"),
            C("input_tokens", "输入 token", "个"),
            C("cache_write_tokens", "写入缓存的 token", "个"),
            C("cache_hit_tokens", "命中缓存的 token", "个"),
            C("output_tokens", "输出 token", "个"),
            C("cost", "费用", "元"),
        ),
        primary_key=("call_uuid",),
        read_mode=ReadMode.APPEND,
        time_column="started_at",
        on_missing=OnMissing.KEEP,
    ),
    ExportView(
        name="api_key",
        title="调用模型的 Key",
        description="每把 Key 属于谁：用户 Key 是人的，客户端 Key 是智能体或系统功能的。",
        source="gw_api_key",
        columns=(
            C("tenant_uuid", "企业编号"),
            C("key_uuid", "Key 编号", expr="uuid"),
            C("user_uuid", "持有人编号"),
            C("client_type", "客户端类型"),
            C("client_code", "客户端编号"),
        ),
        primary_key=("key_uuid",),
        read_mode=ReadMode.SNAPSHOT,
    ),
)
