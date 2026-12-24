"""CodeHost：怎么跟一类实例说话（c4-model/coderepo/code-instances.html 的扩展点）。

账号、公钥、项目成员三组操作，都用实例上的 id；分页、限速和超时由实现负责。
每次调用都直达实例，不缓存。别的领域只认这个接口和下面的值对象，不知道对面是哪种平台。

★ 角色用实例原生的叫法（GitLab 的 developer、GitHub 的 write……），
  先后顺序由项目权限领域的 RoleSet 定。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol

from .kinds import HostKind

__all__ = [
    "PROJECTS_PAGE",
    "CodeHost",
    "HostGroup",
    "HostInfo",
    "HostKey",
    "HostMember",
    "HostProject",
    "HostProjects",
    "HostShare",
    "HostUser",
    "HostUserPage",
    "InviteState",
    "ProjectKind",
    "ProjectRef",
    "UserSpec",
]


class ProjectKind(StrEnum):
    PROJECT = "project"
    GROUP = "group"


@dataclass(frozen=True)
class ProjectRef:
    """指向实例上的一个项目或群组。"""

    kind: ProjectKind
    id: str


@dataclass(frozen=True)
class HostInfo:
    """测试连接的结果：版本、令牌持有人、能不能用。problems 非空就不能接入。"""

    kind: HostKind
    version: str
    holder: str
    is_admin: bool
    scopes: list[str] | None = None
    ssh_endpoint: str | None = None
    expires_at: date | None = None
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class HostUser:
    """实例上的一个用户，每次现取，不落库。"""

    id: str
    username: str
    name: str = ""
    email: str | None = None
    blocked: bool = False
    external: bool = False


@dataclass(frozen=True)
class HostUserPage:
    """实例用户的一页。

    ★ more 看实例给没给满，不看 items 有多少：有的平台不能按名字搜，是取回来再筛的，
      筛完这一页可能是空的，后面还有。
    """

    items: list[HostUser]
    more: bool


class InviteState(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    #: 拒绝了、过期了、被撤回了
    GONE = "gone"


@dataclass(frozen=True)
class UserSpec:
    """在实例上建账号：随机密码、免邮件确认；数字员工一律外部用户。"""

    username: str
    email: str
    name: str
    external: bool = False


@dataclass(frozen=True)
class HostKey:
    """实例上的一把公钥（原文）。"""

    id: str
    title: str
    key: str
    created_at: datetime | None = None


@dataclass(frozen=True)
class HostGroup:
    """上级群组（GitLab 群组、GitHub/Gitea 组织）：成员会继承到下面的项目。"""

    id: str
    path: str


@dataclass(frozen=True)
class HostShare:
    """项目共享给的群组（GitLab 群组共享、GitHub/Gitea 团队）：成员最多得到 max_role。"""

    group_id: str
    path: str
    max_role: str


@dataclass(frozen=True)
class HostProject:
    """实例上的一个项目或群组，每次现取。"""

    ref: ProjectRef
    path: str
    name: str = ""
    description: str = ""
    web_url: str = ""
    #: 上级群组，从根往下（只有 project() 会填）
    ancestors: list[HostGroup] = field(default_factory=list)
    shares: list[HostShare] = field(default_factory=list)


#: 列项目时一页多少个（三家都支持到 50）
PROJECTS_PAGE = 50


@dataclass(frozen=True)
class HostProjects:
    """一页项目。GitLab 项目多了就不给总数，所以只记后面还有没有。

    ★ 按人筛可能在取回来以后才做（Gitea）：这一页剩几个和后面还有没有是两回事。
    """

    items: list[HostProject]
    has_more: bool


@dataclass(frozen=True)
class HostMember:
    """项目或群组上的一个成员：实例用户、角色（原生叫法）、到期日。"""

    user_id: str
    username: str
    role: str
    expires_on: date | None = None
    blocked: bool = False


class CodeHost(Protocol):
    kind: HostKind

    async def info(self) -> HostInfo: ...

    # ── 账号
    async def users(self, page: int = 1, q: str | None = None) -> HostUserPage:
        """实例用户的第 page 页（一页多少条由平台定）。q：用户名或邮箱里有这几个字的。"""
        ...

    async def all_users(self) -> list[HostUser]: ...

    async def user(self, user_id: str) -> HostUser | None: ...

    async def create_user(self, spec: UserSpec) -> HostUser: ...

    async def block_user(self, user_id: str) -> None: ...

    async def invite(self, username: str) -> HostUser: ...

    async def invite_state(self, user_id: str) -> InviteState: ...

    # ── 公钥
    async def keys(self, user_id: str) -> list[HostKey]: ...

    async def add_key(self, user_id: str, title: str, key: str) -> HostKey: ...

    async def delete_key(self, user_id: str, key_id: str) -> None:
        """实例上已经没了就当成功。"""
        ...

    async def key_holder(self, fingerprint: str) -> HostUser | None:
        """这把公钥挂在谁身上（只有 GitLab 查得到）。"""
        ...

    # ── 项目成员
    async def projects(
        self,
        kind: ProjectKind,
        page: int = 1,
        q: str | None = None,
        manageable_by: str | None = None,
    ) -> HostProjects:
        """一页（PROJECTS_PAGE 个）。manageable_by：实例用户 id，只要他能管成员的
        （按他的身份请实例筛）。"""
        ...

    async def project(self, ref: ProjectRef) -> HostProject: ...

    async def members(self, ref: ProjectRef, *, effective: bool) -> list[HostMember]:
        """effective：实例算好的有效成员（含继承、共享）；否则只要直接成员。"""
        ...

    async def group_members(self, group_id: str, *, effective: bool = False) -> list[HostMember]:
        """一个群组（团队）的成员，给项目成员标来源用。effective：含从它的上级群组继承来的
        （共享群组要用：共享给 frontend 时，frontend 从上级继承的成员也得到权限）。"""
        ...

    async def member(
        self, ref: ProjectRef, user_id: str, *, effective: bool = True
    ) -> HostMember | None: ...

    async def put_member(
        self, ref: ProjectRef, user_id: str, role: str, expires_on: date | None
    ) -> None:
        """加成员；已经是直接成员就改角色。"""
        ...

    async def remove_member(self, ref: ProjectRef, user_id: str) -> None:
        """只能移除直接成员。"""
        ...
