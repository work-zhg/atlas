"""全部表，给迁移环境和测试用：导入各领域的模型，让它们登记到 Base.metadata。"""

from ..records import model as _records  # noqa: F401
from .base import Base

__all__ = ["Base"]
