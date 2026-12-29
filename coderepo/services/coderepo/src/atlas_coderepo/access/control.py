from __future__ import annotations

import logging
import time
from collections.abc import Collection, Mapping
from enum import StrEnum
from uuid import UUID

from atlas_tenancy import parse_tenant
from atlas_ucclient import Level

from ..errors import Forbidden, Unauthorized
from ..i18n import t
from .actor import Actor, AuthSnapshot, Via
from .directory import MemberDirectory
from .usercenter import UserCenterGateway

__all__ = ["AccessControl", "Basis", "SubjectGuard"]

logger = logging.getLogger(__name__)


class AccessControl:
    def __init__(self, uc: UserCenterGateway, *, ttl: float, internal_caller: str) -> None:
        self._uc = uc
        self._ttl = ttl
        self.internal_caller = internal_caller
        self._cache: dict[tuple[str, UUID], tuple[float, AuthSnapshot]] = {}

    def forget(self, uid: str, tenant: UUID) -> None:
        self._cache.pop((uid, tenant), None)

    def require_internal_caller(self, headers: Mapping[str, str]) -> None:
        self.require_caller(headers, self.internal_caller)

    @staticmethod
    def require_caller(headers: Mapping[str, str], expected: str) -> None:
        caller = (headers.get("x-caller-app") or "").strip()
        if caller != expected:
            raise Forbidden(
                "INTERNAL_ONLY", t("access.internalOnly", expected=expected), caller=caller or None
            )

    def known_app(self, headers: Mapping[str, str], expected: Collection[str]) -> tuple[str, UUID]:
        caller = (headers.get("x-caller-app") or "").strip()
        if caller not in expected:
            raise Forbidden(
                "INTERNAL_ONLY",
                t("access.internalOnly", expected=list(expected)),
                caller=caller or None,
            )
        return caller, self.app_tenant(headers, caller)

    def app_tenant(self, headers: Mapping[str, str], expected: str) -> UUID:
        self.require_caller(headers, expected)
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if tenant is None:
            raise Unauthorized("NOT_LOGGED_IN", t("access.tenantHeader"))
        return tenant

    async def actor(self, headers: Mapping[str, str], *, via: Via, require_app: bool) -> Actor:
        uid = (headers.get("x-uid") or "").strip()
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if not uid or tenant is None:
            raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst"))
        snap = await self._snapshot(uid, tenant)
        if require_app and not snap.can_access:
            raise Forbidden("APP_FORBIDDEN", t("access.appForbidden"))
        return Actor(uid=uid, tenant_uuid=tenant, via=via, snapshot=snap)

    async def _snapshot(self, uid: str, tenant: UUID) -> AuthSnapshot:
        hit = self._cache.get((uid, tenant))
        if hit and hit[0] > time.monotonic():
            return hit[1]
        snap = await self._uc.snapshot(uid, tenant)
        if len(self._cache) > 10_000:
            self._cache.clear()
        self._cache[(uid, tenant)] = (time.monotonic() + self._ttl, snap)
        return snap

    @staticmethod
    def require(actor: Actor, instance_uuid: UUID, need: Level, *, what: str = "") -> None:
        if actor.level(instance_uuid) < need:
            raise Forbidden(
                "INSTANCE_LEVEL_FORBIDDEN",
                t("access.instanceLevel", what=what or t("action.this"), need=need.text),
                need=need.name,
                scope="instance",
            )

    @staticmethod
    def require_all(actor: Actor, need: Level, *, what: str = "") -> None:
        if actor.all_level < need:
            raise Forbidden(
                "INSTANCE_LEVEL_FORBIDDEN",
                t("access.allLevel", what=what or t("action.this"), need=need.text),
                need=need.name,
                scope="all",
            )


class Basis(StrEnum):
    SELF = "self"
    OWNER = "owner"
    INSTANCE_WRITE = "instance_write"


class SubjectGuard:
    def __init__(self, directory: MemberDirectory) -> None:
        self._directory = directory

    async def may_act_for(
        self, actor: Actor, subject_uid: str, instance_uuid: UUID | None = None
    ) -> Basis:
        basis = await self.basis(actor, subject_uid, instance_uuid)
        if basis is None:
            raise Forbidden(
                "SUBJECT_FORBIDDEN",
                t("access.subjectForbidden"),
                subject=subject_uid,
            )
        logger.info("%s 替 %s 操作（依据 %s）", actor.uid, subject_uid, basis.value)
        return basis

    async def basis(
        self, actor: Actor, subject_uid: str, instance_uuid: UUID | None = None
    ) -> Basis | None:
        if actor.uid == subject_uid:
            return Basis.SELF
        subject = await self._directory.member(subject_uid)
        if subject is not None and subject.is_digital and subject.owner_uid == actor.uid:
            return Basis.OWNER
        if instance_uuid is not None and actor.level(instance_uuid) >= Level.WRITE:
            return Basis.INSTANCE_WRITE
        return None
