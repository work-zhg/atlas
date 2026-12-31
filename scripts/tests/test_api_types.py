from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api_types import tidy

_JSON = "application/json"


def _ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/components/schemas/{name}"}


def _document() -> dict[str, Any]:
    kinds = {
        "oneOf": [_ref("Daily-Input"), _ref("Once")],
        "discriminator": {
            "propertyName": "kind",
            "mapping": {
                "daily": "#/components/schemas/Daily-Input",
                "once": "#/components/schemas/Once",
            },
        },
    }
    daily = {"type": "object", "properties": {"kind": {"type": "string", "const": "daily"}}}
    return {
        "paths": {
            "/tasks": {
                "post": {
                    "requestBody": {"content": {_JSON: {"schema": _ref("Task-Input")}}},
                    "responses": {"200": {"content": {_JSON: {"schema": _ref("Task-Output")}}}},
                }
            }
        },
        "components": {
            "schemas": {
                "Daily-Input": daily,
                "Daily-Output": daily,
                "Once": {"type": "object", "properties": {"kind": {"const": "once"}}},
                "Task-Input": {"type": "object", "properties": {"time": kinds}},
                "Task-Output": {"type": "object", "properties": {"time": _ref("Daily-Output")}},
            }
        },
    }


def _refs(node: Any) -> set[str]:
    if isinstance(node, dict):
        return {v for v in node.values() if isinstance(v, str) and v.startswith("#/")}.union(
            *(_refs(v) for v in node.values())
        )
    if isinstance(node, list):
        return set[str]().union(*(_refs(v) for v in node))
    return set()


def test_renaming_input_and_output_keeps_every_reference_valid() -> None:
    document = tidy(_document())
    schemas = document["components"]["schemas"]
    assert set(schemas) == {"Daily", "DailyInput", "Once", "Task", "TaskInput"}
    assert _refs(document) <= {f"#/components/schemas/{name}" for name in schemas}


def test_a_union_told_apart_by_kind_follows_the_new_names() -> None:
    time = tidy(_document())["components"]["schemas"]["TaskInput"]["properties"]["time"]
    assert time["discriminator"]["mapping"] == {
        "daily": "#/components/schemas/DailyInput",
        "once": "#/components/schemas/Once",
    }
