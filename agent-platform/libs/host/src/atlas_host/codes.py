from __future__ import annotations

__all__ = [
    "HEADER_SESSION",
    "LEGACY_HEADER_SESSION",
    "SUBPROTOCOLS",
    "SUBPROTOCOL_V1",
    "CloseCode",
    "HostErrorCode",
    "should_reconnect",
]

SUBPROTOCOL_V1 = "atlas.host.v1"
SUBPROTOCOLS: tuple[str, ...] = (SUBPROTOCOL_V1,)

HEADER_SESSION = "X-Session-Id"
LEGACY_HEADER_SESSION = "X-Atlas-Session"


class HostErrorCode:
    SESSION_NOT_OPEN = -32010
    SESSION_ALREADY_OPEN = -32011
    TURN_BUSY = -32012
    TURN_NOT_FOUND = -32013
    AGENT_UNAVAILABLE = -32014
    AGENT_ERROR = -32015
    OPEN_TIMEOUT = -32016


class CloseCode:
    NORMAL = 1000
    GOING_AWAY = 1001
    ABNORMAL = 1006
    MESSAGE_TOO_BIG = 1009
    INTERNAL_ERROR = 1011
    PROTOCOL_VIOLATION = 4400
    DEVICE_REJECTED = 4403
    SUPERSEDED = 4409
    SESSION_GONE = 4410


def should_reconnect(code: int | None) -> bool:
    return code not in (CloseCode.SUPERSEDED, CloseCode.SESSION_GONE, CloseCode.DEVICE_REJECTED)
