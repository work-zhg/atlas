from __future__ import annotations

from enum import StrEnum

from ..i18n import t

__all__ = ["CAPABILITY_TEXT", "Capability", "HostKind", "HumanUsernameRule"]


class Capability(StrEnum):
    CREATE_USER = "create_user"
    MANAGE_KEYS = "manage_keys"
    GRANT = "grant"
    EXPIRE = "expire"
    BLOCK_USER = "block_user"
    FILTER_BY_USER = "filter_by_user"


CAPABILITY_TEXT = {
    Capability.CREATE_USER: t("action.createAccount"),
    Capability.MANAGE_KEYS: t("capability.manageKeys"),
    Capability.GRANT: t("capability.grant"),
    Capability.EXPIRE: t("capability.expire"),
    Capability.BLOCK_USER: t("action.blockAccount"),
    Capability.FILTER_BY_USER: t("capability.filterByUser"),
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
        return _WHY_NOT.get((self, cap)) or t(
            "capability.unsupported", label=self.label, capability=CAPABILITY_TEXT[cap]
        )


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
    (HostKind.GITHUB, Capability.CREATE_USER): (t("github.cannotCreateUser")),
    (HostKind.GITHUB, Capability.MANAGE_KEYS): (t("github.cannotManageKeys")),
    (HostKind.GITHUB, Capability.BLOCK_USER): (t("github.cannotBlock")),
    (HostKind.GITHUB, Capability.EXPIRE): t("github.noExpiry"),
    (HostKind.GITHUB, Capability.FILTER_BY_USER): (t("github.cannotFilter")),
    (HostKind.GITEA, Capability.EXPIRE): t("gitea.noExpiry"),
}
