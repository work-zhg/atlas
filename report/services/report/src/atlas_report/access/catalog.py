"""ReportCatalog：本应用在用户中心登记的编码（c4-model/report/code-access.html）。

它们和内置角色「报表管理员」由运营人员在运营中心录入，这里只留检查用的编码，不写注册代码。
"""

from __future__ import annotations

from typing import ClassVar

__all__ = ["ReportCatalog"]


class ReportCatalog:
    APP: ClassVar[str] = "report"
    #: 报表管理：管连接、数据集，能改别人的看板
    OP_MANAGE: ClassVar[str] = "report:manage"
    #: 私有数据集在用户中心登记成的数据类型
    DATA_TYPE: ClassVar[str] = "ReportDataset"
