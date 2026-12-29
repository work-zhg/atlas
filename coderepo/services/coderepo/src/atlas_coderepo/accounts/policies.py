from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from atlas_base import localize

from ..access import Member
from ..errors import Invalid
from ..i18n import t
from ..instances import AccountRule, HostUser, HumanUsernameRule, UserSpec
from .model import Account, LinkState

__all__ = ["AccountNaming", "EmailMatcher"]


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


_INVALID = re.compile(r"[^a-z0-9._-]+")


def slug(raw: str) -> str:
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
                    "MAIL_DOMAIN_REQUIRED",
                    t("account.mailDomainMissing"),
                )
            return UserSpec(
                username=base,
                email=f"{base}@{self.rule.agent_mail_domain}",
                name=localize(t("account.agentName", member=member.name)),
                external=True,
            )
        if not member.email:
            raise Invalid("NO_EMAIL", t("account.noEmail", member=member.name))
        if username:
            base = slug(username)
        elif self.rule.human_username is HumanUsernameRule.EMAIL_PREFIX:
            base = slug(member.email.split("@", 1)[0])
        else:
            base = slug(member.account)
        if not base:
            raise Invalid("BAD_USERNAME", t("account.noUsername"))
        return UserSpec(username=base, email=member.email, name=member.name, external=False)

    def with_username(self, spec: UserSpec, username: str) -> UserSpec:
        email = f"{username}@{self.rule.agent_mail_domain}" if spec.external else spec.email
        return UserSpec(username=username, email=email, name=spec.name, external=spec.external)

    @staticmethod
    def alternatives(base: str, *, auto: bool, tries: int = 5) -> Iterator[str]:
        yield base
        if auto:
            for n in range(2, tries + 2):
                yield f"{base}{n}"
