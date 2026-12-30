from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..errors import Invalid
from ..i18n import t

__all__ = ["MAX_DEPTH", "PARAM_TYPES", "clean", "deref", "inner_of", "resolve", "type_of"]

PARAM_TYPES = ("string", "integer", "number", "boolean", "array", "object")
MAX_DEPTH = 5
_KEYS = ("type", "description", "enum", "required", "items", "properties")
_DESCRIPTION_CHARS = 500
_SCALARS = (str, int, float, bool)


def deref(doc: Mapping[str, Any], obj: Any, depth: int = 0) -> Any:
    while isinstance(obj, dict) and isinstance(obj.get("$ref"), str) and depth < 10:
        ref = obj["$ref"]
        if not ref.startswith("#/"):
            return {}
        node: Any = doc
        for part in ref[2:].split("/"):
            node = (
                node.get(part.replace("~1", "/").replace("~0", "~"))
                if isinstance(node, dict)
                else None
            )
        obj, depth = node or {}, depth + 1
    return obj


def resolve(doc: Mapping[str, Any], schema: Any) -> dict[str, Any]:
    found = deref(doc, schema)
    if not isinstance(found, dict):
        return {}
    for key in ("anyOf", "oneOf", "allOf"):
        options = found.get(key)
        if "type" in found or "properties" in found or not isinstance(options, list):
            continue
        real = [x for x in (deref(doc, o) for o in options) if isinstance(x, dict)]
        real = [x for x in real if x.get("type") != "null"]
        if len(real) == 1:
            outer = {k: v for k, v in found.items() if k != key}
            return {**real[0], **outer}
    return found


def _known_type(schema: Mapping[str, Any]) -> str | None:
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((x for x in kind if x != "null"), None)
    if kind in PARAM_TYPES:
        return str(kind)
    return "object" if "properties" in schema else None


def type_of(schema: Mapping[str, Any]) -> str:
    return _known_type(schema) or "string"


def _listed(schema: Mapping[str, Any], key: str) -> list[Any]:
    found = schema.get(key)
    return found if isinstance(found, list) else []


def inner_of(doc: Mapping[str, Any], schema: Mapping[str, Any]) -> dict[str, Any]:
    out = _inside(doc, schema, 1)
    if "required" in out:
        out["required_properties"] = out.pop("required")
    return out


def _inside(doc: Mapping[str, Any], schema: Mapping[str, Any], depth: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    kind = _known_type(schema)
    choices = [x for x in _listed(schema, "enum") if isinstance(x, _SCALARS)]
    if choices and kind not in ("array", "object"):
        out["enum"] = choices
    if kind == "array" and isinstance(schema.get("items"), dict):
        out["items"] = _shape(doc, schema["items"], depth + 1)
    props = schema.get("properties")
    if kind == "object" and isinstance(props, dict) and props and depth < MAX_DEPTH:
        out["properties"] = {str(k): _shape(doc, v, depth + 1) for k, v in props.items()}
        required = [str(k) for k in _listed(schema, "required") if k in props]
        if required:
            out["required"] = required
    return out


def _shape(doc: Mapping[str, Any], raw: Any, depth: int) -> dict[str, Any]:
    if depth > MAX_DEPTH:
        return {}
    schema = resolve(doc, raw)
    kind = _known_type(schema)
    out: dict[str, Any] = {"type": kind} if kind else {}
    description = str(schema.get("description") or "").strip()[:_DESCRIPTION_CHARS]
    if description:
        out["description"] = description
    return {**out, **_inside(doc, schema, depth)}


def clean(name: str, raw: Mapping[str, Any], kind: str) -> dict[str, Any]:
    inner = {k: raw[k] for k in ("enum", "items", "properties") if raw.get(k) is not None}
    if raw.get("required_properties"):
        inner["required"] = raw["required_properties"]
    out = _clean_inside(name, inner, kind, 1)
    if "required" in out:
        out["required_properties"] = out.pop("required")
    return out


def _clean_inside(
    name: str, raw: Mapping[str, Any], kind: str | None, depth: int
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if (choices := raw.get("enum")) is not None:
        if not isinstance(choices, list) or not choices or kind in ("array", "object"):
            raise Invalid(t("rest.badChoices", name=name))
        if not all(isinstance(x, _SCALARS) for x in choices):
            raise Invalid(t("rest.badChoices", name=name))
        out["enum"] = list(choices)
    if (items := raw.get("items")) is not None:
        if kind != "array":
            raise Invalid(t("rest.itemsNotArray", name=name))
        out["items"] = _clean_shape(f"{name}[]", items, depth + 1)
    props, required = raw.get("properties"), raw.get("required")
    if (props is not None or required) and kind != "object":
        raise Invalid(t("rest.propertiesNotObject", name=name))
    if props is not None:
        if not isinstance(props, Mapping):
            raise Invalid(t("rest.badShape", name=name, keys=list(_KEYS)))
        out["properties"] = {
            str(k): _clean_shape(f"{name}.{k}", v, depth + 1) for k, v in props.items()
        }
    if required:
        if not isinstance(required, list):
            raise Invalid(t("rest.badShape", name=name, keys=list(_KEYS)))
        unknown = [str(k) for k in required if k not in (props or {})]
        if unknown:
            raise Invalid(t("rest.requiredUnknown", name=name, missing=unknown[0]))
        out["required"] = [str(k) for k in required]
    return out


def _clean_shape(name: str, raw: Any, depth: int) -> dict[str, Any]:
    if raw == {}:
        return {}
    if depth > MAX_DEPTH:
        raise Invalid(t("rest.tooDeep", name=name.split(".")[0].rstrip("[]"), max_depth=MAX_DEPTH))
    if not isinstance(raw, Mapping) or any(k not in _KEYS for k in raw):
        raise Invalid(t("rest.badShape", name=name, keys=list(_KEYS)))
    kind = raw.get("type")
    if kind is not None and kind not in PARAM_TYPES:
        raise Invalid(t("rest.badParamType", name=name, param_types=list(PARAM_TYPES)))
    out: dict[str, Any] = {"type": kind} if kind else {}
    description = str(raw.get("description") or "").strip()[:_DESCRIPTION_CHARS]
    if description:
        out["description"] = description
    out.update(_clean_inside(name, raw, kind, depth))
    if kind == "array" and "items" not in out:
        out["items"] = {"type": "string"}
    return out
