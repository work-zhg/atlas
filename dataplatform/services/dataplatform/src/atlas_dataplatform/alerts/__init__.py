"""告警：要让平台数据运维知道的事。记进元数据库、打一行日志，运营中心「数据平台」页面上看。

同一件事只记一次（dedupe_key 唯一）：每个副本都在扫描，同一件事会被发现很多遍。
"""

from .model import Alert, AlertKind
from .service import Alerts

__all__ = ["Alert", "AlertKind", "Alerts"]
