from __future__ import annotations

from typing import Any

import httpx
import pytest
from atlas_mcpgateway.catalog.definitions import schema_from_params
from atlas_mcpgateway.errors import Invalid
from atlas_mcpgateway.upstream import rest
from fake_upstreams import FakeRest
from gateway_testkit import ADMIN, BOB, apply_user_key, as_user, mcp_client
from test_rest import _rest

STEPS = {
    "name": "steps",
    "in": "body",
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "步骤名称"},
            "reviewers": {"type": "array", "items": {"type": "string"}},
            "review_rule": {"type": "string", "enum": ["any", "all"]},
        },
        "required": ["name"],
    },
}


def _mapping(*params: dict[str, Any]) -> dict[str, Any]:
    return {"method": "POST", "path": "/flows", "params": list(params)}


def _doc(schema: dict[str, Any], **schemas: Any) -> dict[str, Any]:
    body = {"content": {"application/json": {"schema": schema}}}
    return {
        "openapi": "3.1.0",
        "paths": {"/flows": {"post": {"operationId": "createFlow", "requestBody": body}}},
        "components": {"schemas": schemas},
    }


def test_the_inside_of_a_list_reaches_the_model() -> None:
    clean = rest.validate(_mapping(STEPS))
    assert clean["params"][0]["items"] == STEPS["items"]
    schema = schema_from_params(clean["params"])
    assert schema["properties"]["steps"] == {"type": "array", "items": STEPS["items"]}


def test_an_object_says_what_it_needs_and_which_values_it_takes() -> None:
    owner = {
        "name": "owner",
        "in": "body",
        "type": "object",
        "properties": {"uid": {"type": "string"}, "tags": {"type": "array"}},
        "required_properties": ["uid"],
        "required": True,
    }
    level = {"name": "level", "in": "query", "type": "string", "enum": ["low", "high"]}
    clean = rest.validate(_mapping(owner, level))
    assert rest.validate(clean) == clean
    schema = schema_from_params(clean["params"])
    assert schema["required"] == ["owner"]
    assert schema["properties"]["owner"]["required"] == ["uid"]
    assert schema["properties"]["owner"]["properties"]["tags"]["items"] == {"type": "string"}
    assert schema["properties"]["level"]["enum"] == ["low", "high"]


def test_a_plain_list_is_still_a_list_of_text() -> None:
    clean = rest.validate(_mapping({"name": "tags", "in": "body", "type": "array"}))
    assert "items" not in clean["params"][0]
    assert schema_from_params(clean["params"])["properties"]["tags"]["items"] == {"type": "string"}


def _nested(levels: int) -> dict[str, Any]:
    shape: dict[str, Any] = {"type": "string"}
    for _ in range(levels):
        shape = {"type": "array", "items": shape}
    return {"name": "deep", "in": "body", **shape}


@pytest.mark.parametrize(
    ("param", "says"),
    [
        ({**STEPS, "type": "string"}, "steps"),
        ({"name": "x", "in": "body", "type": "array", "properties": {}}, "x"),
        ({"name": "x", "in": "body", "type": "array", "items": {"type": "row"}}, "x[]"),
        ({"name": "x", "in": "body", "type": "array", "items": {"minItems": 1}}, "x[]"),
        ({"name": "x", "in": "body", "type": "array", "items": "string"}, "x[]"),
        ({"name": "x", "in": "body", "type": "string", "enum": []}, "x"),
        ({"name": "x", "in": "body", "type": "string", "enum": [{"a": 1}]}, "x"),
        ({"name": "x", "in": "body", "type": "object", "required_properties": ["b"]}, "b"),
        (_nested(5), "deep"),
    ],
)
def test_a_shape_that_is_not_right_is_refused(param: dict[str, Any], says: str) -> None:
    with pytest.raises(Invalid) as refused:
        rest.validate(_mapping(param))
    assert says in str(refused.value)


def test_four_lists_deep_is_fine() -> None:
    assert rest.validate(_mapping(_nested(4)))["params"][0]["items"]["type"] == "array"


def test_openapi_brings_the_inside_along() -> None:
    doc = _doc(
        {"$ref": "#/components/schemas/NewFlow"},
        NewFlow={
            "type": "object",
            "required": ["steps"],
            "properties": {
                "steps": {"type": "array", "items": {"$ref": "#/components/schemas/Step"}},
                "limit": {"anyOf": [{"type": "integer"}, {"type": "null"}], "description": "上限"},
                "owner": {"$ref": "#/components/schemas/Owner"},
                "extra": {"type": "object"},
            },
        },
        Step={
            "type": "object",
            "title": "Step",
            "required": ["name"],
            "properties": {
                "name": {"type": "string", "minLength": 1},
                "rule": {"type": "string", "enum": ["any", "all"]},
                "value": {"anyOf": [{"type": "string"}, {"type": "number"}]},
            },
        },
        Owner={"type": "object", "required": ["uid"], "properties": {"uid": {"type": "string"}}},
    )
    (op,) = rest.parse(doc)
    schema = schema_from_params(op.params)
    assert schema["required"] == ["steps"]
    props = schema["properties"]
    assert props["steps"]["items"] == {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "rule": {"type": "string", "enum": ["any", "all"]},
            "value": {},
        },
        "required": ["name"],
    }
    assert props["limit"] == {"type": "integer", "description": "上限"}
    assert props["owner"]["required"] == ["uid"]
    assert props["extra"] == {"type": "object"}
    assert rest.validate(op.mapping())["params"] == op.params


def test_a_definition_that_refers_to_itself_stops() -> None:
    doc = _doc(
        {"$ref": "#/components/schemas/Node"},
        Node={
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "children": {"type": "array", "items": {"$ref": "#/components/schemas/Node"}},
            },
        },
    )
    (op,) = rest.parse(doc)
    assert rest.validate(op.mapping())["params"] == op.params


async def test_nested_arguments_reach_the_upstream_as_they_are(
    app: Any, client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    body = _rest(upstream_base, name="flows", visibility="public")
    body["connection"]["spec_url"] = ""
    r = await client.post("/api/v1/services", json=body, headers=as_user(ADMIN))
    assert r.status_code == 201, r.text
    mapping = {**_mapping(STEPS), "path": "/tickets"}
    tool = {"name": "build", "description": "建流程", "effect": "write", "mapping": mapping}
    r = await client.post("/api/v1/services/flows/tools", json=tool, headers=as_user(ADMIN))
    assert r.status_code == 201, r.text
    assert r.json()["input_schema"]["properties"]["steps"]["items"] == STEPS["items"]
    key = await apply_user_key(client, BOB)
    steps = [{"name": "初审", "reviewers": ["法务"]}]
    async with mcp_client(app, "flows", key["secret"]) as c:
        (listed,) = await c.list_tools()
        assert listed.input_schema["properties"]["steps"]["items"]["required"] == ["name"]
        result = await c.call_tool_mcp("build", {"steps": steps})
    assert not result.is_error
    assert '"初审"' in result.content[0].text
