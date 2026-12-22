"""AccountProvisioner：在实例上建账号（c4-model/coderepo/code-accounts.html）。

问能力 → 按规则生成用户名和邮箱 → CodeHost.create_user（随机密码、免邮件确认）；GitHub 走邀请。
人建好后用公司邮箱在实例上「忘记密码」设一次密码；数字员工是外部用户，没人用它登录网页。
"""

from __future__ import annotations

from ..access import Member
from ..errors import CodeRepoError, Conflict, NotSupported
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
            f"{spec.username} 和加了数字后缀的用户名都被占用了：请手动填一个",
            username=spec.username,
        )

    @staticmethod
    async def invite(host: CodeHost, username: str) -> HostUser:
        return await host.invite(username.strip().lstrip("@"))
