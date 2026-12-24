"""首个管理员：建根部门、建人、授超级管理员、设为负责人；开通应用时授应用登记的管理员角色。

运营开通、自助注册、首次部署、系统租户都走这一份，几条路开出来的首个管理员一样。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import assembly
from ..authz.grants import GrantService
from ..catalog.builtin import super_role_uuid
from ..db.models import App, Role, Tenant, User
from ..errors import Conflict
from ..kernel.audit import Actor
from ..kernel.tenancy import tenant_scope
from ..settings import UCSettings
from ..states import Status
from .spec import AdminSpec

__all__ = ["FirstAdmin"]


class FirstAdmin:
    def __init__(self, session: AsyncSession, actor: Actor, settings: UCSettings) -> None:
        self.session = session
        self.actor = actor
        self.persons = assembly.persons(session, actor, settings)
        self.credentials = self.persons.credentials
        self.grants = GrantService(session, actor)

    async def create(
        self, t: Tenant, spec: AdminSpec, *, root_name: str, **detail: Any
    ) -> tuple[User, str | None]:
        """→ (他, 临时密码)；自己设了密码的没有临时密码。

        detail 记进授权的审计，标出是哪条路建的。
        """
        with tenant_scope(self.session, t.uuid):
            org = assembly.org(self.session, self.actor)
            root = await org.root() or await org.create_root(root_name)
            profile = {
                "name": spec.name,
                "account": spec.account,
                "email": spec.email,
                "dept_uuid": root.uuid,
            }
            temp: str | None = None
            if spec.password:
                user = await self.persons.create_with_password(profile, spec.password)
            else:
                user, temp = await self.persons.create(profile)
            role_uuid = await super_role_uuid(self.session)
            if role_uuid is None:
                raise Conflict("CATALOG_NOT_SYNCED", "内置角色还没有同步，请先执行 migrate")
            self.grants.grant_role(role_uuid, "超级管理员", user, **detail)
            root.leader_uuid = user.uuid
            await self.session.flush()
        t.admin_uuid = user.uuid
        await self.session.flush()
        return user, temp

    async def of(self, t: Tenant) -> User:
        if t.admin_uuid is None:
            raise Conflict("ADMIN_UNKNOWN", "这个租户不是运营中心建的，没有记首个管理员")
        with tenant_scope(self.session, t.uuid):
            return await self.persons.get(t.admin_uuid)

    @staticmethod
    def activated(user: User) -> bool:
        """激活了 = 密码已经是他自己的（改过临时密码，或自助注册时自己设的）：补发会替掉它。"""
        return user.last_login_at is not None or user.activated_at is not None

    async def reissue(self, t: Tenant, user: User) -> str:
        with tenant_scope(self.session, t.uuid):
            _user, temp, _expires = await self.credentials.reset(user.uuid)
        return temp

    async def grant_app_roles(self, t: Tenant, apps: Sequence[App]) -> None:
        """把应用登记的「租户管理员角色」授给他。应用没登记、他已经不在或停用了，就不授；
        已经授过不重复授。"""
        role_ids = [a.tenant_admin_role_uuid for a in apps if a.tenant_admin_role_uuid is not None]
        if not role_ids or t.admin_uuid is None:
            return
        with tenant_scope(self.session, t.uuid):
            admin = await self.session.scalar(select(User).where(User.uuid == t.admin_uuid))
            if admin is None or admin.status != Status.ACTIVE:
                return
            granted = await self.grants.direct_roles(admin.uuid, role_ids)
            rows = await self.session.execute(
                select(Role.uuid, Role.name).where(Role.uuid.in_(role_ids))
            )
            names = dict(rows.tuples().all())
            for role_uuid in dict.fromkeys(role_ids):
                if role_uuid not in granted:
                    self.grants.grant_role(
                        role_uuid, names.get(role_uuid, ""), admin, tenant_admin_role=True
                    )
            await self.session.flush()
