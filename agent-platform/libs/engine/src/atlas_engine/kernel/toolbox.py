from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from pydantic import BaseModel, ValidationError

from atlas_engine.contracts.errors import InvalidSpec
from atlas_engine.contracts.ledger import ToolDefinition
from atlas_engine.contracts.permission import ToolEffect
from atlas_engine.contracts.tools import ToolSpec
from atlas_engine.i18n import t

__all__ = ["Toolbox", "checked"]


class Toolbox:
    def __init__(
        self, tools: Iterable[ToolSpec], *, hidden: Callable[[str], bool] | None = None
    ) -> None:
        self._tools: dict[str, ToolSpec] = {}
        for tool in tools:
            if tool.name in self._tools:
                raise InvalidSpec(t("spec.toolRepeated", name=tool.name), tool=tool.name)
            self._tools[tool.name] = tool
        self._hidden = hidden or (lambda _name: False)

    def find(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def hidden(self, name: str) -> bool:
        return self._hidden(name)

    def changes(self, name: str) -> bool:
        tool = self._tools.get(name)
        return tool.changes if tool is not None else False

    def effects(self) -> dict[str, ToolEffect]:
        return {name: tool.effect for name, tool in self._tools.items()}

    def visible(self) -> tuple[ToolDefinition, ...]:
        return tuple(
            tool.definition for name, tool in self._tools.items() if not self._hidden(name)
        )


def checked(tool: ToolSpec, args: dict[str, Any]) -> tuple[dict[str, Any], str]:
    parameters = tool.parameters
    if isinstance(parameters, type) and issubclass(parameters, BaseModel):
        try:
            given = parameters.model_validate(args)
        except ValidationError as exc:
            return {}, _said(exc)
        return {name: getattr(given, name) for name in type(given).model_fields}, ""
    missing = [name for name in parameters.get("required") or [] if name not in args]
    if missing:
        known = parameters.get("properties") or {}
        extra = [name for name in args if name not in known]
        lacking = f"少了参数：{'、'.join(str(name) for name in missing)}"
        return {}, lacking + (f"；没有这些参数：{'、'.join(extra)}" if extra else "")
    wrong = [
        f"{name} 应该是 {expected}"
        for name, schema in (parameters.get("properties") or {}).items()
        if name in args and (expected := _mismatch(args[name], schema))
    ]
    return (args, "") if not wrong else ({}, "；".join(wrong))


def _said(exc: ValidationError) -> str:
    parts = []
    for error in exc.errors()[:3]:
        where = ".".join(str(part) for part in error.get("loc", ()))
        parts.append(f"{where}: {error.get('msg')}" if where else str(error.get("msg")))
    return "；".join(parts)


_KINDS: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
}


def _mismatch(value: Any, schema: Any) -> str:
    kind = schema.get("type") if isinstance(schema, dict) else None
    expected = _KINDS.get(kind) if isinstance(kind, str) else None
    if expected is None or value is None:
        return ""
    if isinstance(value, bool) and kind != "boolean":
        return str(kind)
    return "" if isinstance(value, expected) else str(kind)
