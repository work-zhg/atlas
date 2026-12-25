from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = ["ChartIssue", "IssueCategory"]


class IssueCategory(StrEnum):
    TYPE = "type"
    OPTION = "option"
    DATA = "data"
    LIMIT = "limit"
    FIELD = "field"
    COLUMN = "column"


@dataclass(frozen=True)
class ChartIssue:
    category: IssueCategory
    path: str
    message: str
    hint: str = ""

    def text(self) -> str:
        return f"{self.message}；{self.hint}" if self.hint else self.message
