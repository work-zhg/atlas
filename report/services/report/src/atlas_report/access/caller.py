from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from .catalog import ReportCatalog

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
    operations: frozenset[str] = frozenset()
    all_datasets: bool = False
    datasets: frozenset[UUID] = field(default_factory=frozenset)

    def readable(self, ref: DatasetRef) -> bool:
        if ref.visibility is Visibility.PUBLIC:
            return True
        return self.all_datasets or ref.dataset_uuid in self.datasets


@dataclass(frozen=True)
class Caller:
    tenant_uuid: UUID
    auth_uid: str
    operator_uid: str
    snapshot: GrantSnapshot
    manage_operation: str = ReportCatalog.OP_MANAGE

    @property
    def manager(self) -> bool:
        return self.manage_operation in self.snapshot.operations

    @property
    def name(self) -> str:
        return self.snapshot.name or self.snapshot.account or self.operator_uid

    def readable(self, ref: DatasetRef) -> bool:
        return self.snapshot.readable(ref)
