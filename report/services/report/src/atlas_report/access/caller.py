from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from atlas_dataviews import Asker
from atlas_ucclient import Level

__all__ = ["Caller", "DatasetRef", "GrantSnapshot", "Visibility"]


class Visibility(StrEnum):
    PUBLIC = "public"
    PRIVATE = "private"


@dataclass(frozen=True)
class DatasetRef:
    dataset_uuid: UUID
    name: str
    visibility: Visibility


@dataclass(frozen=True)
class GrantSnapshot:
    tenant_uuid: UUID
    name: str = ""
    account: str = ""
    can_access: bool = False
    manager: bool = False
    platform: bool = False
    every: Level = Level.NONE
    levels: Mapping[UUID, Level] = field(default_factory=dict)

    @property
    def datasets(self) -> list[UUID]:
        return [u for u, level in self.levels.items() if level >= Level.READ]

    def level(self, ref: DatasetRef) -> Level:
        return max(self.every, self.levels.get(ref.dataset_uuid, Level.NONE))

    def readable(self, ref: DatasetRef) -> bool:
        return ref.visibility is Visibility.PUBLIC or self.level(ref) >= Level.READ

    def owns(self, ref: DatasetRef) -> bool:
        return ref.visibility is Visibility.PRIVATE and self.level(ref) >= Level.OWNER


@dataclass(frozen=True)
class Caller:
    tenant_uuid: UUID
    auth_uid: str
    operator_uid: str
    snapshot: GrantSnapshot

    @property
    def manager(self) -> bool:
        return self.snapshot.manager

    @property
    def platform(self) -> bool:
        return self.snapshot.platform

    @property
    def asker(self) -> Asker:
        return Asker(self.tenant_uuid, self.auth_uid, self.platform)

    @property
    def name(self) -> str:
        return self.snapshot.name or self.snapshot.account or self.operator_uid

    def readable(self, ref: DatasetRef) -> bool:
        return self.snapshot.readable(ref)
