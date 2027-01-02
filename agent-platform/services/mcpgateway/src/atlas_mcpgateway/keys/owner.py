from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..errors import Invalid
from ..i18n import t

__all__ = ["AGENT", "KeyOwner"]

AGENT = "Agent"

_CODE_MAX = 128


@dataclass(frozen=True)
class KeyOwner:
    key_type: str
    user_uuid: UUID | None = None
    client_type: str | None = None
    client_code: str | None = None

    @classmethod
    def user(cls, user_uuid: UUID) -> KeyOwner:
        return cls("user", user_uuid=user_uuid)

    @classmethod
    def client(cls, client_type: str, client_code: str) -> KeyOwner:
        code = client_code.strip()
        if not code or len(code) > _CODE_MAX:
            raise Invalid(t("client.badCode", code_max=_CODE_MAX))
        return cls("client", client_type=client_type, client_code=code)

    def target(self) -> str:
        if self.key_type == "user":
            return f"key:user:{self.user_uuid}"
        return f"key:client:{self.client_type}:{self.client_code}"
