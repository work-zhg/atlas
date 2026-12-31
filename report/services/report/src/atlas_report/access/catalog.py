from __future__ import annotations

from typing import ClassVar

__all__ = ["ReportCatalog"]


class ReportCatalog:
    APP: ClassVar[str] = "report"
    OP_MANAGE: ClassVar[str] = "report:manage"
    OP_PLATFORM: ClassVar[str] = "platform_report:manage"
    DATA_TYPE: ClassVar[str] = "ReportDataset"
