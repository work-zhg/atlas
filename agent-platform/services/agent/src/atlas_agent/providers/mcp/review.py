from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from .catalog import McpToolDef
from .config import McpServerConfig

__all__ = ["ReviewIndex", "ReviewStatus", "review_status"]

ReviewIndex = Mapping[str, Mapping[tuple[str, str], str]]
ReviewStatus = Literal["ok", "invalid", "pending_review", "rejected"]


def review_status(
    config: McpServerConfig, tool: McpToolDef, reviews: ReviewIndex | None
) -> ReviewStatus:
    if not tool.usable:
        return "invalid"
    decision = (reviews or {}).get(config.name, {}).get((tool.name, tool.digest))
    if decision == "rejected":
        return "rejected"
    if decision == "approved" or not config.review_required:
        return "ok"
    return "pending_review"
