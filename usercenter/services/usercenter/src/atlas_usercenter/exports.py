from __future__ import annotations

from atlas_dataexport import ExportColumn as C
from atlas_dataexport import ExportView, ReadMode

__all__ = ["EXPORTS"]

EXPORTS = (
    ExportView(
        name="tenant",
        title="企业",
        description="每家企业现在叫什么、什么时候开通的。停用的也在。",
        source="uc_tenant",
        columns=(
            C("tenant_uuid", "企业编号", expr="uuid"),
            C("tenant_name", "企业", expr="name"),
            C("opened_at", "开通时间", expr="created_at"),
        ),
        primary_key=("tenant_uuid",),
        read_mode=ReadMode.SNAPSHOT,
    ),
    ExportView(
        name="user",
        title="人员",
        description="每个人和数字员工现在叫什么、在哪个部门。停用的也在；数字员工没有部门。",
        source="uc_user",
        columns=(
            C("tenant_uuid", "企业编号"),
            C("user_uuid", "人员编号", expr="uuid"),
            C("user_name", "姓名", expr="name"),
            C("user_type", "人员类型"),
            C("dept_uuid", "部门编号"),
        ),
        primary_key=("user_uuid",),
        read_mode=ReadMode.SNAPSHOT,
    ),
    ExportView(
        name="dept",
        title="部门",
        description="每个部门现在叫什么。",
        source="uc_dept",
        columns=(
            C("tenant_uuid", "企业编号"),
            C("dept_uuid", "部门编号", expr="uuid"),
            C("dept_name", "部门", expr="name"),
        ),
        primary_key=("dept_uuid",),
        read_mode=ReadMode.SNAPSHOT,
    ),
)
