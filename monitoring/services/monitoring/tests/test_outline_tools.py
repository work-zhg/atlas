from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import jsonschema
import yaml
from atlas_mcpgateway.catalog.definitions import check, schema_from_params
from atlas_mcpgateway.invocation.grant import IdentityGrant
from atlas_mcpgateway.invocation.service import CallerIdentity
from atlas_mcpgateway.upstream import rest
from atlas_monitoring.api.app import create_app
from atlas_monitoring.outline.shapes import NotPublished, NotSaved, NotSwitched
from atlas_skill.check.package import Limits
from atlas_skill.check.service import PackageCheck
from kit import City

ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / "monitoring/skill/package"
SERVICE = yaml.safe_load((ROOT / "deploy/server/mcp-business-alerts.yaml").read_text())
TOOLS: dict[str, dict[str, Any]] = {tool["name"]: tool for tool in SERVICE["tools"]}
GUIDE = (PACKAGE / "references/choose-alert.md").read_text()


def _schema(tool: Mapping[str, Any]) -> dict[str, Any]:
    return schema_from_params(rest.validate(tool["mapping"])["params"])


def _parts(shape: Mapping[str, Any], at: str = "") -> Iterator[tuple[str, str | None, Any, Any]]:
    required = tuple(sorted(shape.get("required") or ()))
    yield at, shape.get("type"), tuple(sorted(shape.get("enum") or ())), required
    if isinstance(shape.get("items"), dict):
        yield from _parts(shape["items"], f"{at}[]")
    for name, inner in (shape.get("properties") or {}).items():
        yield from _parts(inner, f"{at}.{name}")


def test_the_registered_tools_say_what_the_api_takes() -> None:
    api = {(op.method, op.path): op for op in rest.parse(create_app().openapi())}
    for name, tool in TOOLS.items():
        rest.check_name(name)
        mapping = rest.validate(tool["mapping"])
        takes = [p for p in api[(mapping["method"], mapping["path"])].params if p["in"] != "header"]
        assert {(p["name"], p["in"]) for p in mapping["params"]} == {
            (p["name"], p["in"]) for p in takes
        }, name
        assert set(_parts(_schema(tool))) == set(_parts(schema_from_params(takes))), name
        assert check(SERVICE["name"], name, _schema(tool)) == []


def test_only_what_changes_a_rule_asks_the_user_first() -> None:
    effects = {name: tool["effect"] for name, tool in TOOLS.items()}
    reads = {"alert_find", "alert_views", "alert_read_rule", "alert_try"}
    assert {name for name, effect in effects.items() if effect == "read"} == reads
    assert set(effects.values()) == {"read", "write"}


def test_the_skill_market_accepts_the_package() -> None:
    package = PackageCheck.load_dir(PACKAGE, Limits(1024 * 1024, 20, 256 * 1024))
    parsed = PackageCheck.parse(package, description_max=1024)
    assert parsed.slug == "business-alerts" == SERVICE["name"] and not parsed.has_scripts
    assert not PackageCheck.content_scan(package).hits


def test_the_skill_names_every_tool_and_every_answer() -> None:
    skill = (PACKAGE / "SKILL.md").read_text()
    named = set(re.findall(r"`(alert_[a-z_]+)`", skill + GUIDE))
    assert named == set(TOOLS)
    for kind in (NotSaved, NotPublished, NotSwitched):
        for answer in kind.__value__.__args__:
            assert answer in skill, answer
            assert answer in json.dumps(SERVICE, ensure_ascii=False), answer


async def test_every_tool_works_through_the_gateway(city: City) -> None:
    lin = city.lin()
    await lin.channel("财务群")
    company = lin.company.uuid
    grant = IdentityGrant("t-1", lin.uid, lin.uid, company)
    identity = CallerIdentity(key_uid=lin.uid, grant=grant, tenant=company).headers()

    async def use(tool: str, **arguments: Any) -> dict[str, Any]:
        jsonschema.validate(arguments, _schema(TOOLS[tool]))
        mapping = rest.validate(TOOLS[tool]["mapping"])
        out = await rest.call(
            city.http, "http://test", mapping, arguments, headers=identity, query={}
        )
        assert not out.get("isError"), out
        return dict(out["structuredContent"])

    assert (await use("alert_find", q="费用"))["rules"] == []
    (view,) = (await use("alert_views", view="模型用量日汇总"))["views"]
    query = (
        f"SELECT dept_name, SUM(cost) AS cost FROM {view['name']} "
        f"WHERE {view['date_column']} = CURDATE() GROUP BY dept_name"
    )
    tried = await use("alert_try", query=query, conditions=[{"when": "cost > 50"}])
    assert tried["would_ring"]["count"] == 1
    name = "部门费用超限"
    conditions = [{"when": "cost > 50", "channels": ["财务群"]}]
    made = await use("alert_create_rule", name=name, query=query, conditions=conditions)
    changed = await use("alert_update_rule", rule=name, rev=made["rev"], tell_recovery=False)
    assert (changed["saved"], changed["tell_recovery"]) == (True, False)
    out = await use("alert_publish_rule", rule=made["link"], rev=changed["rev"])
    assert (out["published"], out["ringing_count"]) == (True, 1)
    off = await use("alert_switch_rule", rule=name, enabled=False)
    assert (off["switched"], off["state"]) == (True, "off")
    assert (await use("alert_read_rule", rule=name))["state"] == "off"


async def test_the_examples_in_the_skill_are_true(city: City) -> None:
    lin = city.lin()
    for channel in ("财务群", "总经理"):
        await lin.channel(channel)

    [example] = re.findall(r"```json\n(.+?)```", GUIDE, re.S)
    args = json.loads(example)
    jsonschema.validate(args, _schema(TOOLS["alert_create_rule"]))
    made = await lin("POST", "/outlines/rules", args)
    assert (made["saved"], made["problems"]) == (True, [])
    assert made["trial"]["would_ring"]["objects"][0]["value"] == "2,700 元"

    [query] = re.findall(r"```sql\n(.+?)```", GUIDE, re.S)
    [when] = re.findall(r"^条件写 `(.+?)`", GUIDE, re.M)
    trial = {"query": query, "conditions": [{"when": when}]}
    tried = await lin("POST", "/outlines/trial", trial)
    assert "problems" not in tried
    assert {c["name"] for c in tried["columns"]} == {"model", "failure_rate", "calls"}
    assert tried["count"] == 2
