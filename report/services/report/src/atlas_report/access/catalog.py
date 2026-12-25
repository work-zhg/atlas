from __future__ import annotations

from typing import ClassVar

__all__ = ["ReportCatalog"]


class ReportCatalog:
    APP: ClassVar[str] = "report"
    OP_MANAGE: ClassVar[str] = "report:manage"
    DATA_TYPE: ClassVar[str] = "ReportDataset"
