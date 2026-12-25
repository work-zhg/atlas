from __future__ import annotations

from enum import StrEnum

__all__ = ["CAPABILITY_TEXT", "Capability", "HostKind", "HumanUsernameRule"]


class Capability(StrEnum):
    CREATE_USER = "create_user"
    MANAGE_KEYS = "manage_keys"
    GRANT = "grant"
    EXPIRE = "expire"
    BLOCK_USER = "block_user"
    FILTER_BY_USER = "filter_by_user"


CAPABILITY_TEXT = {
    Capability.CREATE_USER: "创建账号",
    Capability.MANAGE_KEYS: "代管 SSH 公钥",
    Capability.GRANT: "项目授权",
    Capability.EXPIRE: "权限到期",
    Capability.BLOCK_USER: "停用账号",
    Capability.FILTER_BY_USER: "按成员筛出能管的项目",
}


class HostKind(StrEnum):
    GITLAB = "gitlab"
    GITHUB = "github"
    GITEA = "gitea"

    @property
    def label(self) -> str:
        return _TITLE[self]

    def capabilities(self) -> frozenset[Capability]:
        return _CAPS[self]

    def can(self, cap: Capability) -> bool:
        return cap in _CAPS[self]

    def cannot_reason(self, cap: Capability) -> str:
        return _WHY_NOT.get((self, cap)) or f"{self.label} 不支持「{CAPABILITY_TEXT[cap]}」"


class HumanUsernameRule(StrEnum):
    """在实例上为人建账号时的用户名：和平台账号相同，或用邮箱前缀。"""

    SAME_AS_ACCOUNT = "same_as_account"
    EMAIL_PREFIX = "email_prefix"


_TITLE = {HostKind.GITLAB: "GitLab", HostKind.GITHUB: "GitHub", HostKind.GITEA: "Gitea"}

_CAPS: dict[HostKind, frozenset[Capability]] = {
    HostKind.GITLAB: frozenset(Capability),
    HostKind.GITHUB: frozenset({Capability.GRANT}),
    HostKind.GITEA: frozenset(Capability) - {Capability.EXPIRE},
}

_WHY_NOT = {
    (HostKind.GITHUB, Capability.CREATE_USER): (
        "GitHub 不能用接口建账号：请对方先注册（机器人账号手工注册），再邀请进组织"
    ),
    (HostKind.GITHUB, Capability.MANAGE_KEYS): (
        "GitHub 只能由本人在 GitHub 设置里添加 SSH 公钥，不能代管"
    ),
    (HostKind.GITHUB, Capability.BLOCK_USER): (
        "GitHub 不能停用账号，只能移出组织：请到 GitHub 组织设置里移除"
    ),
    (HostKind.GITHUB, Capability.EXPIRE): "GitHub 没有权限到期",
    (HostKind.GITHUB, Capability.FILTER_BY_USER): (
        "GitHub 不能按你的身份筛出项目：请到 GitHub 上看，或请实例管理员操作"
    ),
    (HostKind.GITEA, Capability.EXPIRE): "Gitea 没有权限到期",
}
