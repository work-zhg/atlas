"""全部表，给迁移环境和测试用：导入各领域的模型，让它们登记到 Base.metadata。"""

from ..alerts import model as _alerts  # noqa: F401
from ..catalog import model as _catalog  # noqa: F401
from ..outlet import model as _outlet  # noqa: F401
from ..release import model as _release  # noqa: F401
from ..runs import model as _runs  # noqa: F401
from ..schedule import model as _schedule  # noqa: F401
from ..warehouse import accounts as _accounts  # noqa: F401
from .base import Base

__all__ = ["Base"]
