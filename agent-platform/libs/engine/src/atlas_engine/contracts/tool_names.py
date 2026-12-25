from __future__ import annotations

__all__ = [
    "ASK_USER_QUESTION",
    "CHART_TOOL",
    "CLI_BUILTIN_TOOLS",
    "INSPECT_SCREENSHOT",
    "RENDER_CHART",
    "REQUEST_TAKEOVER",
    "SUBAGENT_TOOL",
]

ASK_USER_QUESTION = "ask_user_question"

SUBAGENT_TOOL = "task"

REQUEST_TAKEOVER = "request_takeover"

INSPECT_SCREENSHOT = "inspect_screenshot"

CHART_TOOL = "chart"
RENDER_CHART = "render_chart"

CLI_BUILTIN_TOOLS: frozenset[str] = frozenset({CHART_TOOL})
