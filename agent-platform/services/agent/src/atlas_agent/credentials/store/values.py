from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from pydantic import SecretStr

from ...errors import Conflict, NotFound

if TYPE_CHECKING:
    from ...db.models import Credential
    from ..sites.values import SiteRef

__all__ = [
    "CredentialEvents",
    "CredentialInput",
    "CredentialNotFound",
    "CredentialOwner",
    "CredentialRemoved",
    "CredentialRotated",
    "OpenCredential",
    "OwnerKind",
    "SlotTaken",
]


class CredentialNotFound(NotFound):
    code = "CREDENTIAL_NOT_FOUND"


class SlotTaken(Conflict):
    code = "CREDENTIAL_SLOT_TAKEN"


class OwnerKind(StrEnum):
    TENANT = "tenant"
    USER = "user"
    AGENT = "agent"


@dataclass(frozen=True)
class CredentialOwner:
    kind: OwnerKind
    uuid: UUID
    agent_uuid: UUID | None = None

    @classmethod
    def tenant(cls, tenant_uuid: UUID) -> CredentialOwner:
        return cls(OwnerKind.TENANT, tenant_uuid)

    @classmethod
    def person(cls, uid: UUID) -> CredentialOwner:
        return cls(OwnerKind.USER, uid)

    @classmethod
    def employee(cls, agent: Any) -> CredentialOwner:
        assert agent.digital_employee_uid is not None
        return cls(OwnerKind.AGENT, agent.digital_employee_uid, agent.agent_uuid)

    @classmethod
    def of_row(cls, row: Credential) -> CredentialOwner:
        return cls(OwnerKind(row.owner_kind), row.owner_uuid, row.agent_uuid)

    def same(self, other: CredentialOwner) -> bool:
        return self.kind is other.kind and self.uuid == other.uuid


@dataclass(frozen=True)
class CredentialInput:
    name: str | None = None
    sites: tuple[SiteRef, ...] | None = None
    secret: SecretStr | None = field(default=None, repr=False)
    passphrase: SecretStr | None = field(default=None, repr=False)
    username: str | None = None
    how: str | None = None
    header: str | None = None
    secret_flag: bool | None = None
    note: str | None = None
    generate: bool = False


@dataclass(frozen=True)
class OpenCredential:
    credential_uuid: UUID
    kind: str
    name: str
    version: int
    public: dict[str, Any]
    secret: SecretStr | None = field(repr=False)


@dataclass(frozen=True)
class CredentialRemoved:
    credential_uuid: UUID
    owner: CredentialOwner
    kind: str
    version: int


@dataclass(frozen=True)
class CredentialRotated:
    credential_uuid: UUID
    owner: CredentialOwner
    version: int
    name: str
    public_key: str


class CredentialEvents(Protocol):
    async def removed(self, event: CredentialRemoved, actor: UUID | None) -> None: ...
    async def rotated(self, event: CredentialRotated, actor: UUID | None) -> None: ...
