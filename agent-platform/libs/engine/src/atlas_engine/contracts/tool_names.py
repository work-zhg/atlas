from __future__ import annotations

__all__ = [
    "ASK_USER_QUESTION",
    "CHART_TOOL",
    "CLI_BUILTIN_TOOLS",
    "INSPECT_SCREENSHOT",
    "NOTIFY_ME",
    "PROPOSE_TASK",
    "RENDER_CHART",
    "REQUEST_TAKEOVER",
    "SUBAGENT_TOOL",
]

ASK_USER_QUESTION = "ask_user_question"

SUBAGENT_TOOL = "task"

REQUEST_TAKEOVER = "request_takeover"

INSPECT_SCREENSHOT = "inspect_screenshot"

NOTIFY_ME = "notify_me"
PROPOSE_TASK = "propose_task"

CHART_TOOL = "chart"
RENDER_CHART = "render_chart"

CLI_BUILTIN_TOOLS: frozenset[str] = frozenset({CHART_TOOL})
