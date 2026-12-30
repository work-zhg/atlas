from __future__ import annotations

import secrets
from dataclasses import dataclass, field

__all__ = ["OutletCredential"]


@dataclass(frozen=True)
class OutletCredential:
    account: str
    password: str = field(repr=False)

    @classmethod
    def generate(cls, account: str) -> OutletCredential:
        return cls(account, secrets.token_urlsafe(24))
