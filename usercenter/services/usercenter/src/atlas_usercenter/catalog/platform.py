from __future__ import annotations

__all__ = ["PLATFORM_APPS"]

PLATFORM_APPS: frozenset[str] = frozenset(
    {
        "atlas",
        "coderepo",
        "dataplatform",
        "logquery",
        "mcp-gateway",
        "memory",
        "message",
        "model-gateway",
        "monitoring",
        "opscenter",
        "report",
        "skill",
        "teamflow",
        "wiki",
    }
)
