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
from atlas_monitoring.business.outline.shapes import NotPublished, NotSaved, NotSwitched
from atlas_skill.check.package import Limits
from atlas_skill.check.service import PackageCheck
from business_kit import ALL, City, two_months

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
    reads = {"alert_find", "alert_metrics", "alert_read_rule", "alert_try"}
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
    company = await city.company("企业甲")
    two_months(city.warehouse, company.database)
    admin = city.person(company, "赵六", *ALL)
    await admin.channel("财务群")
    grant = IdentityGrant("t-1", admin.uid, admin.uid, company.uuid)
    identity = CallerIdentity(key_uid=admin.uid, grant=grant, tenant=company.uuid).headers()

    async def use(tool: str, **arguments: Any) -> dict[str, Any]:
        jsonschema.validate(arguments, _schema(TOOLS[tool]))
        mapping = rest.validate(TOOLS[tool]["mapping"])
        out = await rest.call(
            city.http, "http://test", mapping, arguments, headers=identity, query={}
        )
        assert not out.get("isError"), out
        return dict(out["structuredContent"])

    assert (await use("alert_find", q="费用"))["rules"] == []
    assert (await use("alert_metrics", metric="模型费用", by="部门"))["objects"] == ["研发部"]
    about = {"metric": "模型费用", "group": "部门", "within": "部门", "only": ["研发部"]}
    assert (await use("alert_try", **about, tries=[{"value": 5000}]))["bars"][0]["now"] == 1
    name = "部门费用超限"
    levels = [{"value": 5000, "channels": ["财务群"]}]
    made = await use("alert_create_rule", name=name, **about, levels=levels)
    changed = await use(
        "alert_update_rule",
        rule=name,
        rev=made["rev"],
        clear=["group", "only"],
        tell_recovery=False,
    )
    assert "group" not in changed and "only" not in changed
    assert (changed["saved"], changed["tell_recovery"]) == (True, False)
    out = await use("alert_publish_rule", rule=made["link"], rev=changed["rev"])
    assert (out["published"], out["ringing_count"]) == (True, 1)
    off = await use("alert_switch_rule", rule=name, enabled=False)
    assert (off["switched"], off["state"]) == (True, "off")
    assert (await use("alert_read_rule", rule=name))["state"] == "off"


async def test_the_examples_in_the_skill_are_true(city: City) -> None:
    company = await city.company("企业甲")
    two_months(city.warehouse, company.database)
    admin = city.person(company, "赵六", *ALL)
    for channel in ("财务群", "总经理"):
        await admin.channel(channel)

    [example] = re.findall(r"```json\n(.+?)```", GUIDE, re.S)
    args = json.loads(example)
    jsonschema.validate(args, _schema(TOOLS["alert_create_rule"]))
    made = await admin("POST", "/outlines/rules", args)
    assert (made["saved"], made["problems"]) == (True, [])

    rows = re.findall(r"^\| ([\d,]+) \| (.+?) \|", GUIDE, re.M)
    tries = [{"value": float(value.replace(",", ""))} for value, _ in rows]
    body = {"metric": args["metric"], "tries": tries}
    jsonschema.validate(body, _schema(TOOLS["alert_try"]))
    tried = await admin("POST", "/outlines/trial", body)
    days = [b["last_month_on"] for b in tried["bars"]]
    said = [re.match(r"(\d+) 日就到了", text) for _, text in rows]
    assert [int(d[-2:]) if d else None for d in days] == [int(m[1]) if m else None for m in said]
    month, until = (
        round(float(tried["figures"][k].split()[0].replace(",", "")))
        if k == "now"
        else round(float(tried["figures"]["history"][k].split()[0].replace(",", "")))
        for k in ("last_month", "now")
    )
    assert f"上月整月 {month:,} 元、本月到 22 日 {until:,} 元" in GUIDE
