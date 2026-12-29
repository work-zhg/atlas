from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from atlas_ucclient import AuthzSnapshot

__all__ = ["Caller"]


@dataclass(frozen=True)
class Caller:
    tenant_uuid: UUID
    uid: str
    auth_uid: str
    snapshot: AuthzSnapshot

    @property
    def name(self) -> str:
        return self.snapshot.name or self.snapshot.account or self.auth_uid

    def creator(self, agent_uid: str | None) -> UUID | None:
        return UUID(self.auth_uid) if agent_uid in (None, self.auth_uid) else None
