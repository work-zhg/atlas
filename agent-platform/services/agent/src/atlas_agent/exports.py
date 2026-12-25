from __future__ import annotations

from atlas_dataexport import ExportColumn as C
from atlas_dataexport import ExportView, ReadMode

__all__ = ["EXPORTS"]

EXPORTS = (
    ExportView(
        name="thread",
        title="会话",
        description="会话是谁建的，含子智能体的会话。模型调用记录里的会话编号就是它。",
        source="thread",
        columns=(
            C("tenant_uuid", "企业编号"),
            C("thread_uuid", "会话编号"),
            C("created_by_uuid", "建会话的人"),
        ),
        primary_key=("thread_uuid",),
        read_mode=ReadMode.SNAPSHOT,
    ),
    ExportView(
        name="agent",
        title="智能体",
        description="每个智能体现在叫什么，草稿和归档的也在。",
        source="agent",
        columns=(
            C("tenant_uuid", "企业编号"),
            C("agent_uuid", "智能体编号"),
            C("agent_name", "智能体", expr="name"),
        ),
        primary_key=("agent_uuid",),
        read_mode=ReadMode.SNAPSHOT,
    ),
)
