from __future__ import annotations

from ..access import Member
from ..errors import CodeRepoError, Conflict, NotSupported
from ..i18n import t
from ..instances import Capability, CodeHost, HostUser, Instance
from .policies import AccountNaming

__all__ = ["AccountProvisioner"]


class AccountProvisioner:
    @staticmethod
    async def create(
        instance: Instance, host: CodeHost, member: Member, username: str | None = None
    ) -> HostUser:
        if not instance.can(Capability.CREATE_USER):
            raise NotSupported(instance.host_kind.cannot_reason(Capability.CREATE_USER))
        naming = AccountNaming(instance.rule)
        spec = naming.spec_for(member, username)
        last: CodeRepoError | None = None
        # 逐个：用户名被占用了才试下一个
        for candidate in naming.alternatives(spec.username, auto=username is None):
            try:
                return await host.create_user(naming.with_username(spec, candidate))
            except Conflict as exc:
                if exc.code != "USERNAME_TAKEN":
                    raise
                last = exc
        assert last is not None
        if username is not None:
            raise last
        raise Conflict(
            "USERNAME_TAKEN",
            t("account.usernameTaken", username=spec.username),
            username=spec.username,
        )

    @staticmethod
    async def invite(host: CodeHost, username: str) -> HostUser:
        return await host.invite(username.strip().lstrip("@"))
