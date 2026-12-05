"""项目权限领域：实例上的项目和群组、谁有什么角色、谁能管成员。全部现取现写，不建表。

依赖账号（他在这个实例的账号；没有就建）和实例（现取、改实例上的成员）。
"""

from .policy import ActorRef, ManageDecision, ManagePolicy
from .roles import Role, RoleSet
from .service import AddResult, GrantService, MembersPage, ProjectsPage
from .sources import MemberSource, MemberView, SourceResolver

__all__ = [
    "ActorRef",
    "AddResult",
    "GrantService",
    "ManageDecision",
    "ManagePolicy",
    "MemberSource",
    "MemberView",
    "MembersPage",
    "ProjectsPage",
    "Role",
    "RoleSet",
    "SourceResolver",
]
