from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import jsonschema
import yaml
from atlas_mcpgateway.catalog.definitions import check, schema_from_params
from atlas_mcpgateway.upstream import rest
from atlas_skill.check.package import Limits
from atlas_skill.check.service import PackageCheck
from atlas_teamflow.api.app import create_app
from atlas_teamflow.outline.reach import Ability
from atlas_teamflow.outline.templates import NotPublished, NotSaved
from atlas_teamflow.projects.service import MissingWhat
from kit import World, ok

ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / "teamflow/skill/package"
SERVICE = yaml.safe_load((ROOT / "deploy/server/mcp-teamflow-flows.yaml").read_text())
TOOLS: dict[str, dict[str, Any]] = {tool["name"]: tool for tool in SERVICE["tools"]}


def _schema(tool: Mapping[str, Any]) -> dict[str, Any]:
    return schema_from_params(rest.validate(tool["mapping"])["params"])


def _parts(shape: Mapping[str, Any], at: str = "") -> Iterator[tuple[str, str | None, Any, Any]]:
    required = tuple(sorted(shape.get("required") or ()))
    yield at, shape.get("type"), tuple(shape.get("enum") or ()), required
    if isinstance(shape.get("items"), dict):
        yield from _parts(shape["items"], f"{at}[]")
    for name, inner in (shape.get("properties") or {}).items():
        yield from _parts(inner, f"{at}.{name}")


def test_the_registered_tools_say_what_the_api_takes() -> None:
    api = {(op.method, op.path): op for op in rest.parse(create_app().openapi())}
    for name, tool in TOOLS.items():
        rest.check_name(name)
        mapping = rest.validate(tool["mapping"])
        op = api[(mapping["method"], mapping["path"])]
        takes = [p for p in op.params if p["in"] != "header"]
        assert {(p["name"], p["in"]) for p in mapping["params"]} == {
            (p["name"], p["in"]) for p in takes
        }, name
        assert set(_parts(_schema(tool))) == set(_parts(schema_from_params(takes))), name
        assert check(SERVICE["name"], name, _schema(tool)) == []
        assert tool["effect"] == ("read" if mapping["method"] == "GET" else "write")


def test_the_node_agents_do_not_get_these_tools() -> None:
    forms = yaml.safe_load((ROOT / "deploy/server/mcp-teamflow.yaml").read_text())
    assert forms["name"] != SERVICE["name"]
    assert not {tool["name"] for tool in forms["tools"]} & set(TOOLS)


def test_the_skill_market_accepts_the_package() -> None:
    package = PackageCheck.load_dir(PACKAGE, Limits(1024 * 1024, 20, 256 * 1024))
    parsed = PackageCheck.parse(package, description_max=1024)
    assert parsed.slug == "teamflow" and not parsed.has_scripts
    assert not PackageCheck.by_rules(package, parsed).risks


def test_the_skill_names_every_tool_and_only_real_answers() -> None:
    skill = (PACKAGE / "SKILL.md").read_text()
    assert set(re.findall(r"`(teamflow_\w+)`", skill)) == set(TOOLS)
    told = skill + json.dumps(SERVICE, ensure_ascii=False)
    values = (Ability, MissingWhat, NotPublished, NotSaved)
    answers = {value for kind in values for value in kind.__value__.__args__} - {"not_published"}
    assert {value for value in answers if value not in told} == set()


async def test_the_example_in_the_skill_builds_a_flow_without_errors() -> None:
    text = (PACKAGE / "references/design-flow.md").read_text()
    [example] = re.findall(r"```json\n(.+?)```", text, re.S)
    args = json.loads(example)
    jsonschema.validate(args, _schema(TOOLS["teamflow_create_template"]))
    li = World().as_("li")
    ok(await li.post("/api/v1/teams", {"name": args["team"]}), 201)
    made = ok(await li.post("/api/v1/outlines/templates", args))
    assert [p for p in made["problems"] if p["level"] == "error"] == []
    assert [step.get("track") for step in made["steps"]] == [None, "1-1", "1-2", None]
    assert [f["required_at"] for f in made["fields"]] == [["发起"], ["发起"]]
