"""账号领域的两条策略（c4-model/coderepo/code-accounts.html 的 EmailMatcher、AccountNaming）。

EmailMatcher   现算候选：实例用户没有已关联、已邀请的对应；邮箱和某个成员完全一致（忽略大小写）；
               这一对没被否认过；成员没离职、在本实例还没有账号。数字员工没有邮箱，不参与。
AccountNaming  按实例的新账号规则定用户名和邮箱：人用平台账号或邮箱前缀、公司邮箱；
               数字员工用前缀 + 名字、noreply 邮箱、外部用户。自动生成的用户名被占用时加数字后缀。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from ..access import Member
from ..errors import Invalid
from ..instances import AccountRule, HostUser, HumanUsernameRule, UserSpec
from .model import Account, LinkState

__all__ = ["AccountNaming", "EmailMatcher", "Unmatched"]


class EmailMatcher:
    @staticmethod
    def candidates(
        remote_users: Iterable[HostUser], members: Iterable[Member], accounts: Iterable[Account]
    ) -> list[tuple[HostUser, Member]]:
        rows = list(accounts)
        taken_remote = {a.remote_user_id for a in rows if a.is_active()}
        taken_subject = {a.subject_uid for a in rows if a.is_active()}
        rejected = {
            (a.remote_user_id, a.subject_uid) for a in rows if a.link_state is LinkState.REJECTED
        }
        by_email = {
            m.email.strip().lower(): m for m in members if m.active and not m.is_digital and m.email
        }
        pairs: list[tuple[HostUser, Member]] = []
        for u in remote_users:
            if u.id in taken_remote or not u.email:
                continue
            m = by_email.get(u.email.strip().lower())
            if m is None or m.uid in taken_subject or (u.id, m.uid) in rejected:
                continue
            pairs.append((u, m))
        return pairs


class Unmatched:
    """对不上的账号：现取实例上的全部账号，去掉有对应的，剩下的就是。"""

    @staticmethod
    def of(remote_users: Iterable[HostUser], accounts: Iterable[Account]) -> list[HostUser]:
        taken = {a.remote_user_id for a in accounts if a.is_active()}
        return [u for u in remote_users if u.id not in taken]


_INVALID = re.compile(r"[^a-z0-9._-]+")


def slug(raw: str) -> str:
    """GitLab 用户名：字母数字和 . _ -，不能以符号开头结尾。"""
    s = _INVALID.sub("-", raw.strip().lower())
    s = re.sub(r"[-._]{2,}", "-", s).strip("-._")
    return s[:50]


@dataclass(frozen=True)
class AccountNaming:
    rule: AccountRule

    def spec_for(self, member: Member, username: str | None = None) -> UserSpec:
        if member.is_digital:
            prefix = self.rule.agent_prefix
            base = slug(username) if username else slug(member.account) or slug(member.name)
            if not base:
                base = slug(member.uid.replace("-", ""))[:12]
            if not base.startswith(prefix.lower()):
                base = slug(f"{prefix}{base}")
            if not self.rule.agent_mail_domain:
                raise Invalid(
                    "MAIL_DOMAIN_REQUIRED", "实例设置里没填数字员工的邮箱域名，建不了数字员工的账号"
                )
            return UserSpec(
                username=base,
                email=f"{base}@{self.rule.agent_mail_domain}",
                name=f"{member.name}（智能体）",
                external=True,
            )
        if not member.email:
            raise Invalid("NO_EMAIL", f"{member.name} 在用户中心没有邮箱，建不了账号")
        if username:
            base = slug(username)
        elif self.rule.human_username is HumanUsernameRule.EMAIL_PREFIX:
            base = slug(member.email.split("@", 1)[0])
        else:
            base = slug(member.account)
        if not base:
            raise Invalid("BAD_USERNAME", "定不出合法的用户名：请手动填写")
        return UserSpec(username=base, email=member.email, name=member.name, external=False)

    def with_username(self, spec: UserSpec, username: str) -> UserSpec:
        """换一个用户名（被占用时加后缀）：数字员工的 noreply 邮箱跟着换。"""
        email = f"{username}@{self.rule.agent_mail_domain}" if spec.external else spec.email
        return UserSpec(username=username, email=email, name=spec.name, external=spec.external)

    @staticmethod
    def alternatives(base: str, *, auto: bool, tries: int = 5) -> Iterator[str]:
        """自动生成的用户名被占用时依次试 base2、base3……；手填的只试它自己。"""
        yield base
        if auto:
            for n in range(2, tries + 2):
                yield f"{base}{n}"
