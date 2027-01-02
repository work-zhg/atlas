from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any
from urllib.parse import quote
from uuid import UUID

from ..capability.candidates import one_line
from ..errors import Forbidden, NotFound
from ..i18n import t
from ..providers.mcp.gateway import McpGatewayClient
from ..skills import SkillClient
from .material import Material, picked_whole

if TYPE_CHECKING:
    from ..settings import Settings

__all__ = ["DescriptionSources"]

_MANUAL_CHARS = 8000
_FILES = 60
_PARAMS = 30
_PARAM_CHARS = 120


class DescriptionSources:
    def __init__(self, settings: Settings, who: UUID, *, skills: SkillClient | None = None) -> None:
        self._settings = settings
        self._who = who
        url = settings.skill_base_url
        self._skills = skills or (SkillClient(url) if url else None)

    async def skill(self, slug: str) -> Material:
        path = f"/api/v1/skills/{quote(slug, safe='')}/description"
        found = await self._skills.read_as(self._who, path) if self._skills is not None else None
        if found is None:
            raise NotFound(t("description.missing"))
        if not found["editable"]:
            raise Forbidden(t("description.notYours"))
        return Material(
            kind="skill",
            target=slug,
            group=slug,
            name=slug,
            title=slug,
            description=str(found["description"]),
            detail={
                "manual": str(found["manual"])[:_MANUAL_CHARS],
                "files": list(found["files"])[:_FILES],
            },
        )

    async def service(self, name: str) -> list[Material]:
        if not self._settings.mcp_gateway_url:
            raise NotFound(t("description.missing"))
        found = await McpGatewayClient(self._settings.mcp_gateway_url).service(quote(name, safe=""))
        if found is None:
            raise NotFound(t("description.missing"))
        if not found["can_manage"]:
            raise Forbidden(t("description.notYours"))
        title = str(found["display_name"] or name)
        tools = [x for x in found["tools"] if x["status"] == "active" and not x["issues"]]
        materials = [
            Material(
                kind="tool",
                target=f"{name}/{tool['name']}",
                group=name,
                name=str(tool["name"]),
                title=title,
                description=str(tool["scene"] or ""),
                base=str(tool["description"] or ""),
                detail={"params": _params(tool["input_schema"])},
            )
            for tool in tools
        ]
        if picked_whole(len(tools)):
            materials.append(
                Material(
                    kind="service",
                    target=name,
                    group=name,
                    name=title,
                    title=title,
                    description=str(found["description"] or ""),
                    detail={
                        "tools": [f"{one.name}：{one_line(one.told, 200)}" for one in materials]
                    },
                )
            )
        return materials


def _params(schema: Mapping[str, Any]) -> list[str]:
    fields = (schema or {}).get("properties") or {}
    return [
        f"{name}：{one_line(str((spec or {}).get('description') or ''), _PARAM_CHARS)}".rstrip("：")
        for name, spec in list(fields.items())[:_PARAMS]
        if isinstance(spec, dict)
    ]
