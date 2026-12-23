"""给数据平台的导出视图（c4-model/dataplatform/code-catalog.html）：人在哪个部门、部门叫什么。

视图在每次迁移时照这里重建（migrations/env.py），改了声明重新部署就生效。
★ 只加不改：改名、改含义、删列会让下游算错。新旧一起放一段时间。
★ 不放：账号、邮箱、手机号、登录时间和地址。
"""

from __future__ import annotations

from atlas_dataexport import ExportColumn as C
from atlas_dataexport import ExportView, ReadMode

__all__ = ["EXPORTS"]

EXPORTS = (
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
