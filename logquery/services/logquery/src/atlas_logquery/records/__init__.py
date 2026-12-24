"""查询记录：日志里有所有企业的事，谁查了什么要留得下来。"""

from .model import QueryRecord
from .service import QueryRecords, RecordCleanup

__all__ = ["QueryRecord", "QueryRecords", "RecordCleanup"]
