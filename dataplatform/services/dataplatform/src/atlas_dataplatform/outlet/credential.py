from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from uuid import UUID

from .model import account_name

__all__ = ["OutletCredential"]


@dataclass(frozen=True)
class OutletCredential:
    account: str
    password: str = field(repr=False)

    @classmethod
    def generate(cls, tenant_uuid: UUID) -> OutletCredential:
        return cls(account_name(tenant_uuid), secrets.token_urlsafe(24))
