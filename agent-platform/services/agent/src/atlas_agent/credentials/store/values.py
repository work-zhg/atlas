"""凭据库的值对象、领域事件和错误（c4-model/agent/credentials/code-credentials-store.html）。

CredentialOwner   凭据归谁：租户（共享）、人、数字员工（它的 uid，加所属智能体，判谁能管）
CredentialInput   接口交进来的一份（网站还是 id，由凭据库交网站领域解析）
OpenCredential    取原文的结果：只给下发领域，原文包在 SecretStr 里
CredentialRemoved · CredentialRotated   删除、换新后发出；代码仓库账号领域订阅
"""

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
    kind = "credential_not_found"


class SlotTaken(Conflict):
    """同一主体里这个槽已经有一条了（同一个变量名、同一个文件、同一个网站）。"""

    kind = "credential_slot_taken"


class OwnerKind(StrEnum):
    TENANT = "tenant"
    USER = "user"
    AGENT = "agent"


@dataclass(frozen=True)
class CredentialOwner:
    """凭据归谁。uuid：租户 uuid / 人的 uid / 数字员工的 uid。

    agent_uuid：数字员工所属的智能体（判谁能管）；下发时由会话算出，用不到，不填。
    """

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
        """agent：智能体行（db.models.Agent），digital_employee_uid 不能为空。"""
        assert agent.digital_employee_uid is not None
        return cls(OwnerKind.AGENT, agent.digital_employee_uid, agent.agent_uuid)

    @classmethod
    def of_row(cls, row: Credential) -> CredentialOwner:
        return cls(OwnerKind(row.owner_kind), row.owner_uuid, row.agent_uuid)

    def same(self, other: CredentialOwner) -> bool:
        """同一个主体（不看 agent_uuid：下发时算出的主体不带它）。"""
        return self.kind is other.kind and self.uuid == other.uuid


@dataclass(frozen=True)
class CredentialInput:
    """接口交进来的一份。修改时为 None 的字段表示不改。generate = SSH 密钥由平台生成。"""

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
    """解开的一条：给下发领域排进沙箱。"""

    credential_uuid: UUID
    kind: str
    name: str
    version: int
    public: dict[str, Any]
    #: 非机密的环境变量没有原文（值在 public 里）
    secret: SecretStr | None = field(repr=False)


@dataclass(frozen=True)
class CredentialRemoved:
    credential_uuid: UUID
    owner: CredentialOwner
    kind: str
    version: int


@dataclass(frozen=True)
class CredentialRotated:
    """平台生成的 SSH 密钥换了一对：version 是新版本。"""

    credential_uuid: UUID
    owner: CredentialOwner
    version: int
    name: str
    public_key: str


class CredentialEvents(Protocol):
    """领域事件的订阅方（代码仓库账号领域实现）。凭据库不认识 coderepo，只发出事件。"""

    async def removed(self, event: CredentialRemoved, actor: UUID | None) -> None: ...
    async def rotated(self, event: CredentialRotated, actor: UUID | None) -> None: ...
