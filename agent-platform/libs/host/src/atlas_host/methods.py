from __future__ import annotations

__all__ = [
    "AGENT_UPDATE",
    "BRIDGE_TO_SERVER",
    "DEVICE_REJECTED",
    "PERMISSION_ASK",
    "PERMISSION_WITHDRAW",
    "SERVER_TO_BRIDGE",
    "SESSION_ACK",
    "SESSION_ATTACH",
    "SESSION_CLOSE",
    "SESSION_ENDED",
    "SESSION_OPEN",
    "SESSION_STATE",
    "TOOL_CALL",
    "TURN_CANCEL",
    "TURN_START",
    "TURN_STATE",
]

SESSION_OPEN = "session.open"
SESSION_ATTACH = "session.attach"
SESSION_ACK = "session.ack"
SESSION_CLOSE = "session.close"
TURN_START = "turn.start"
TURN_CANCEL = "turn.cancel"

SESSION_STATE = "session.state"
SESSION_ENDED = "session.ended"
TURN_STATE = "turn.state"
PERMISSION_ASK = "permission.ask"
PERMISSION_WITHDRAW = "permission.withdraw"
AGENT_UPDATE = "agent.update"
TOOL_CALL = "tool.call"

DEVICE_REJECTED = "device.rejected"

SERVER_TO_BRIDGE = frozenset(
    {SESSION_OPEN, SESSION_ATTACH, SESSION_ACK, SESSION_CLOSE, TURN_START, TURN_CANCEL}
)
BRIDGE_TO_SERVER = frozenset(
    {
        SESSION_STATE,
        SESSION_ENDED,
        TURN_STATE,
        PERMISSION_ASK,
        PERMISSION_WITHDRAW,
        AGENT_UPDATE,
        TOOL_CALL,
    }
)
