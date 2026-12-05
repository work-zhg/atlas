"""全部表的汇总（迁移、测试清库、运营接口删租户用）。表定义在各自的领域包里。"""

from ..accounts.model import Account
from ..instances.model import Instance
from .base import Base

__all__ = ["Account", "Base", "Instance"]
