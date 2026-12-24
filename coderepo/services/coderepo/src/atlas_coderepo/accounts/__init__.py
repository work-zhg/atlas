"""账号领域：实例账号和平台成员的对应（表 cr_account，库里唯一存实例相关数据的地方）。

依赖实例（现取用户、建、停用）和身份与权限（成员目录）。
"""

from .model import ACTIVE_STATES, Account, LinkState
from .policies import AccountNaming, EmailMatcher
from .provisioner import AccountProvisioner
from .repository import AccountRepository
from .service import AccountService, BlockResult, UnmatchedPage

__all__ = [
    "ACTIVE_STATES",
    "Account",
    "AccountNaming",
    "AccountProvisioner",
    "AccountRepository",
    "AccountService",
    "BlockResult",
    "EmailMatcher",
    "LinkState",
    "UnmatchedPage",
]
