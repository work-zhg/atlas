from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from .auth.sessions import SessionStore
from .authz.super_admin import SuperAdminGuard
from .catalog.enablement import AppEnablement
from .directory.credentials import CredentialService
from .directory.digital import DigitalEmployeeService
from .directory.org import OrgService
from .directory.persons import PersonService
from .kernel.audit import Actor
from .settings import UCSettings

__all__ = ["credentials", "digital_employees", "org", "persons"]


def org(session: AsyncSession, actor: Actor) -> OrgService:
    return OrgService(session, actor, SuperAdminGuard(session, actor))


def credentials(session: AsyncSession, actor: Actor, settings: UCSettings) -> CredentialService:
    return CredentialService(session, actor, settings, SessionStore(session))


def persons(session: AsyncSession, actor: Actor, settings: UCSettings) -> PersonService:
    return PersonService(
        session,
        actor,
        credentials(session, actor, settings),
        SessionStore(session),
        SuperAdminGuard(session, actor),
    )


def digital_employees(session: AsyncSession, actor: Actor) -> DigitalEmployeeService:
    return DigitalEmployeeService(session, actor, AppEnablement.on(session))
