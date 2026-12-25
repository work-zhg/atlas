from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from ..catalog.menus import MenuNode
from ..db.models import Credential, Tenant, User
from ..kernel.audit import Actor

__all__ = ["Carrier", "Principal"]


class Carrier(StrEnum):
    GATEWAY = "GATEWAY"
    BEARER = "BEARER"
    COOKIE = "COOKIE"


@dataclass(frozen=True)
class Principal:
    user: User
    credential: Credential
    tenant: Tenant
    operations: frozenset[str]
    menus: list[MenuNode]
    session_uuid: UUID | None
    carrier: Carrier

    @property
    def actor(self) -> Actor:
        return Actor.user(self.user.uuid)

    def has(self, op: str) -> bool:
        return op in self.operations
