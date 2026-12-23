"""目录（c4-model/dataplatform/code-catalog.html）：全平台的「菜单」。

有哪些表、每张怎么来、谁是谁的上游。两个来处：业务系统的导出清单（自动加一张原始层的表和一个同步
任务）、代码仓库里的加工 SQL（一个文件产出一张表，上游从 SQL 里读出来）。不跑任务，也不碰数据。
"""

from .definitions import TotalRule, TransformFile, load_topics
from .graph import CatalogProblem, TaskGraph, TaskInfo
from .inspector import SqlInspector, Violation
from .model import Column, Layer, ReadMode, SourceStatus, TableInfo, TaskKind
from .policy import ColumnPolicy, SchemaChange
from .reader import SourceError, SourceReader, SourceSpec, SourceView
from .service import CatalogService

__all__ = [
    "CatalogProblem",
    "CatalogService",
    "Column",
    "ColumnPolicy",
    "Layer",
    "ReadMode",
    "SchemaChange",
    "SourceError",
    "SourceReader",
    "SourceSpec",
    "SourceStatus",
    "SourceView",
    "SqlInspector",
    "TableInfo",
    "TaskGraph",
    "TaskInfo",
    "TaskKind",
    "TotalRule",
    "TransformFile",
    "Violation",
    "load_topics",
]
