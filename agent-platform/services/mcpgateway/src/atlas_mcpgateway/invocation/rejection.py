from __future__ import annotations

from enum import StrEnum
from typing import Any

from atlas_base import localize

__all__ = ["Reason", "Rejection"]


class Reason(StrEnum):
    SERVICE_NOT_FOUND = "service_not_found"
    SERVICE_DISABLED = "service_disabled"
    KEY_MISSING = "key_missing"
    KEY_INVALID = "key_invalid"
    GRANT_INVALID = "grant_invalid"
    FORBIDDEN = "forbidden"
    HOLDER_INACTIVE = "holder_inactive"
    AUTHZ_UNAVAILABLE = "authz_unavailable"
    TOOL_UNKNOWN = "tool_unknown"
    INVALID_PARAMS = "invalid_params"
    UPSTREAM_UNAVAILABLE = "upstream_unavailable"
    UPSTREAM_ERROR = "upstream_error"


_CODES: dict[Reason, tuple[int, int]] = {
    Reason.SERVICE_NOT_FOUND: (404, -32040),
    Reason.SERVICE_DISABLED: (403, -32041),
    Reason.KEY_MISSING: (401, -32042),
    Reason.KEY_INVALID: (401, -32043),
    Reason.GRANT_INVALID: (401, -32047),
    Reason.FORBIDDEN: (403, -32044),
    Reason.HOLDER_INACTIVE: (403, -32048),
    Reason.AUTHZ_UNAVAILABLE: (503, -32045),
    Reason.TOOL_UNKNOWN: (200, -32046),
    Reason.INVALID_PARAMS: (200, -32602),
    Reason.UPSTREAM_UNAVAILABLE: (200, -32050),
    Reason.UPSTREAM_ERROR: (200, -32051),
}


class Rejection(Exception):
    def __init__(
        self, reason: Reason, message: str, *, forwarded: bool = False, **extra: Any
    ) -> None:
        super().__init__(message)
        self.reason, self.message, self.forwarded, self.extra = reason, message, forwarded, extra

    @property
    def code(self) -> int:
        return _CODES[self.reason][1]

    @property
    def http_status(self) -> int:
        return _CODES[self.reason][0]

    def error(self, service: str) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": localize(self.message),
            "data": {
                "reason": self.reason.value,
                "forwarded": self.forwarded,
                "service": service,
                **self.extra,
            },
        }
