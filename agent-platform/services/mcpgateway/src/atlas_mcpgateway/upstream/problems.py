from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = ["AuthHint", "ConnectProblem"]


class ConnectProblem(StrEnum):
    """连不上一个服务的原因。页面按它说明是哪里的问题、找谁处理。"""

    HOST_UNKNOWN = "host_unknown"
    NOT_ALLOWED = "not_allowed"
    UNREACHABLE = "unreachable"
    LOGIN_REQUIRED = "login_required"
    CREDENTIAL_REJECTED = "credential_rejected"
    NOT_MCP = "not_mcp"
    NOT_API_DOCUMENT = "not_api_document"
    BAD_DESCRIPTOR = "bad_descriptor"
    BASE_URL_MISSING = "base_url_missing"
    NO_REFLECTION = "no_reflection"
    SERVICE_ERROR = "service_error"

    @property
    def about_credential(self) -> bool:
        return self in (ConnectProblem.LOGIN_REQUIRED, ConnectProblem.CREDENTIAL_REJECTED)

    @classmethod
    def refused(cls, *, with_credential: bool) -> ConnectProblem:
        return cls.CREDENTIAL_REJECTED if with_credential else cls.LOGIN_REQUIRED


@dataclass(frozen=True)
class AuthHint:
    type: str = "bearer"
    key: str | None = None
    where: str | None = None
    token_url: str | None = None

    @classmethod
    def of(cls, challenge: str | None) -> AuthHint:
        scheme = (challenge or "").strip().partition(" ")[0].lower()
        return cls("basic") if scheme == "basic" else cls()
