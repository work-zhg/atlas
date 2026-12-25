from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from atlas_ucclient import Level

__all__ = ["Actor", "AuthSnapshot", "Via"]


class Via(StrEnum):
    GATEWAY = "gateway"
    ATLAS = "atlas"


@dataclass(frozen=True)
class AuthSnapshot:
    name: str = ""
    account: str = ""
    can_access: bool = False
    all_level: Level = Level.NONE
    by_instance: dict[UUID, Level] = field(default_factory=dict)

    def level(self, instance_uuid: UUID) -> Level:
        return max(self.all_level, self.by_instance.get(instance_uuid, Level.NONE))


@dataclass(frozen=True)
class Actor:
    uid: str
    tenant_uuid: UUID
    via: Via
    snapshot: AuthSnapshot

    @property
    def name(self) -> str:
        return self.snapshot.name or self.snapshot.account or self.uid

    def level(self, instance_uuid: UUID) -> Level:
        return self.snapshot.level(instance_uuid)

    @property
    def all_level(self) -> Level:
        return self.snapshot.all_level
