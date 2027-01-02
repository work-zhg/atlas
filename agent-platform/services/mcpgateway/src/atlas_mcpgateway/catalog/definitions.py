from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..i18n import t
from ..upstream.kinds import Effect
from .effects import EffectPolicy

__all__ = [
    "SERVICE_NAME_PATTERN",
    "ToolDefinition",
    "annotations_for",
    "check",
    "content_hash",
    "define",
    "digest_of",
    "effect_of",
    "model_name",
    "normalize",
    "read_only",
    "schema_from_params",
]

SERVICE_NAME_PATTERN = r"^[a-z][a-z0-9-]{1,23}$"
_MODEL_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def model_name(service: str, tool: str) -> str | None:
    name = f"{service}__{tool}"
    return name if _MODEL_NAME.match(name) else None


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def read_only(annotations: Mapping[str, Any] | None) -> bool:
    return (annotations or {}).get("readOnlyHint") is True


def digest_of(
    name: str, description: str, schema: Mapping[str, Any], annotations: Mapping[str, Any] | None
) -> str:
    parts: list[Any] = [name, description, dict(schema)]
    if read_only(annotations):
        parts.append({"readOnlyHint": True})
    return _sha(_canonical(parts))


def content_hash(digests: Iterable[str]) -> str:
    return _sha(_canonical(sorted(digests)))


def effect_of(annotations: Mapping[str, Any] | None) -> Effect:
    a = annotations or {}
    if a.get("readOnlyHint") is True:
        return "read"
    if a.get("destructiveHint") is True:
        return "destructive"
    return "write"


def annotations_for(effect: Effect) -> dict[str, Any]:
    if effect == "read":
        return {"readOnlyHint": True}
    return {"readOnlyHint": False, "destructiveHint": effect == "destructive"}


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any] | None
    digest: str
    issues: tuple[str, ...]

    @property
    def effect(self) -> Effect:
        return EffectPolicy.judge(effect_of(self.annotations), self.name)


def check(service: str, name: str, schema: Mapping[str, Any]) -> list[str]:
    issues: list[str] = []
    if model_name(service, name) is None:
        issues.append(t("tool.nameForModel", name=repr(name)))
    if schema.get("type") != "object":
        issues.append(t("tool.schemaNotObject"))
    return issues


def define(
    service: str,
    name: str,
    description: str,
    schema: Mapping[str, Any],
    annotations: Mapping[str, Any] | None,
) -> ToolDefinition:
    annotations = {k: v for k, v in (annotations or {}).items() if v is not None} or None
    return ToolDefinition(
        name=name,
        description=description,
        input_schema=dict(schema),
        annotations=annotations,
        digest=digest_of(name, description, schema, annotations),
        issues=tuple(check(service, name, schema)),
    )


def normalize(service: str, raw: Mapping[str, Any]) -> ToolDefinition:
    schema = raw.get("inputSchema")
    annotations = raw.get("annotations")
    return define(
        service,
        str(raw.get("name") or ""),
        str(raw.get("description") or ""),
        dict(schema) if isinstance(schema, dict) else {},
        dict(annotations) if isinstance(annotations, dict) else None,
    )


def schema_from_params(params: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    props: dict[str, Any] = {}
    required: list[str] = []
    for p in params:
        if p.get("fixed") not in (None, ""):
            continue
        prop: dict[str, Any] = {"type": p.get("type") or "string"}
        if prop["type"] == "array":
            prop["items"] = p.get("items") or {"type": "string"}
        if p.get("description"):
            prop["description"] = str(p["description"])
        if p.get("enum"):
            prop["enum"] = list(p["enum"])
        if p.get("properties"):
            prop["properties"] = p["properties"]
        if p.get("required_properties"):
            prop["required"] = list(p["required_properties"])
        props[str(p["name"])] = prop
        if p.get("required"):
            required.append(str(p["name"]))
    return {"type": "object", "properties": props, **({"required": required} if required else {})}
