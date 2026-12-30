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
from atlas_report.dashboards import CHART_TYPES
from atlas_report.outline.charts import SHAPES
from atlas_report.outline.shapes import ChartType, NotPublished, NotSaved
from atlas_skill.check.package import Limits
from atlas_skill.check.service import PackageCheck
from conftest import TENANT, Env

ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / "report/skill/package"
SERVICE = yaml.safe_load((ROOT / "deploy/server/mcp-report-dashboards.yaml").read_text())
TOOLS: dict[str, dict[str, Any]] = {tool["name"]: tool for tool in SERVICE["tools"]}
GUIDE = (PACKAGE / "references/design-dashboard.md").read_text()


def _schema(tool: Mapping[str, Any]) -> dict[str, Any]:
    return schema_from_params(rest.validate(tool["mapping"])["params"])


def _parts(shape: Mapping[str, Any], at: str = "") -> Iterator[tuple[str, str | None, Any, Any]]:
    required = tuple(sorted(shape.get("required") or ()))
    yield at, shape.get("type"), tuple(sorted(shape.get("enum") or ())), required
    if isinstance(shape.get("items"), dict):
        yield from _parts(shape["items"], f"{at}[]")
    for name, inner in (shape.get("properties") or {}).items():
        yield from _parts(inner, f"{at}.{name}")


def test_the_registered_tools_say_what_the_api_takes(env: Env) -> None:
    api = {(op.method, op.path): op for op in rest.parse(env.app.openapi())}
    for name, tool in TOOLS.items():
        rest.check_name(name)
        mapping = rest.validate(tool["mapping"])
        takes = [p for p in api[(mapping["method"], mapping["path"])].params if p["in"] != "header"]
        assert {(p["name"], p["in"]) for p in mapping["params"]} == {
            (p["name"], p["in"]) for p in takes
        }, name
        assert set(_parts(_schema(tool))) == set(_parts(schema_from_params(takes))), name
        assert check(SERVICE["name"], name, _schema(tool)) == []


def test_only_what_changes_a_dashboard_asks_the_user_first() -> None:
    effects = {name: tool["effect"] for name, tool in TOOLS.items()}
    reads = {"report_find", "report_read_dataset", "report_try_chart", "report_read_dashboard"}
    assert {name for name, effect in effects.items() if effect == "read"} == reads
    assert set(effects.values()) == {"read", "write"}


def test_the_skill_market_accepts_the_package() -> None:
    package = PackageCheck.load_dir(PACKAGE, Limits(1024 * 1024, 20, 256 * 1024))
    parsed = PackageCheck.parse(package, description_max=1024)
    assert parsed.slug == "report-dashboards" == SERVICE["name"] and not parsed.has_scripts
    assert not PackageCheck.content_scan(package).hits


def test_the_skill_names_every_tool_and_every_answer() -> None:
    skill = (PACKAGE / "SKILL.md").read_text()
    named = set(re.findall(r"`(report_[a-z_]+)`", skill + GUIDE))
    assert named == set(TOOLS)
    for kind in (NotSaved, NotPublished):
        for answer in kind.__value__.__args__:
            assert f"`{answer}`" in skill, answer
            assert answer in json.dumps(SERVICE, ensure_ascii=False), answer


def test_every_chart_type_has_the_same_shape_on_the_page() -> None:
    page = json.loads((ROOT / "report/testdata/chart-shapes.json").read_text())
    assert set(ChartType.__value__.__args__) == set(CHART_TYPES) == set(SHAPES) == set(page)
    assert {k: {"dims": list(s.dims), "metrics": list(s.metrics)} for k, s in SHAPES.items()} == (
        page
    )
    drawn = re.findall(r"^\| [^|]+ \| `(\w+)`", GUIDE, re.M)
    assert set(drawn) == set(CHART_TYPES)


async def _sales(env: Env) -> None:
    conn = (await env.add_dw())["conn_uuid"]
    await env.add_dataset(conn, name="销售月汇总", visibility="public")


async def test_every_tool_works_through_the_gateway(env: Env) -> None:
    await _sales(env)
    uid = env.wang.uid
    grant = IdentityGrant("t-1", uid, uid, TENANT)
    identity = CallerIdentity(key_uid=uid, grant=grant, tenant=TENANT).headers()

    async def use(tool: str, **arguments: Any) -> dict[str, Any]:
        jsonschema.validate(arguments, _schema(TOOLS[tool]))
        mapping = rest.validate(TOOLS[tool]["mapping"])
        out = await rest.call(
            env.http, "http://report", mapping, arguments, headers=identity, query={}
        )
        assert not out.get("isError"), out
        return dict(out["structuredContent"])

    found = await use("report_find", q="销售")
    assert [d["name"] for d in found["datasets"]] == ["销售月汇总"]
    assert (await use("report_read_dataset", dataset="销售月汇总", field="渠道"))["values"]
    about = {"type": "Bar", "dataset": "销售月汇总", "metrics": ["毛利"], "dims": ["渠道"]}
    where = [{"field": "大区", "values": ["华东"]}]
    tried = await use(
        "report_try_chart", **about, where=where, sort={"by": "毛利"}, limit=1, range="ytd"
    )
    assert tried["rows"] == 1 and tried["cut"] is True
    made = await use("report_create_dashboard", name="渠道", charts=[{**about, "title": "毛利"}])
    assert (made["saved"], made["state"]) == (True, "draft")
    changed = await use(
        "report_update_dashboard",
        dashboard="渠道",
        rev=made["rev"],
        charts=[{"title": "毛利", "sort": {"by": "渠道", "desc": False}, "width": "full"}],
        filters=[{"title": "时间", "kind": "time", "range": "l6"}],
    )
    assert (changed["saved"], changed["charts"][0]["width"]) == (True, "full")
    read = await use("report_read_dashboard", dashboard=made["link"] or "渠道", data=True)
    assert read["charts"][0]["data"]["tried"] is True
    out = await use("report_publish_dashboard", dashboard="渠道", rev=read["rev"])
    assert (out["published"], out["state"]) == (True, "published")


async def test_the_examples_in_the_skill_are_true(env: Env) -> None:
    await _sales(env)
    create, update = (json.loads(x) for x in re.findall(r"```json\n(.+?)```", GUIDE, re.S))
    jsonschema.validate(create, _schema(TOOLS["report_create_dashboard"]))
    jsonschema.validate(update, _schema(TOOLS["report_update_dashboard"]))
    headers = env.as_(env.wang)
    r = await env.http.post("/v1/outlines/dashboards", json=create, headers=headers)
    made = r.json()
    assert r.status_code == 200, r.text
    assert (made["saved"], made["problems"], made["rev"]) == (True, [], update["rev"])
    assert all(c["data"]["tried"] and c["data"]["rows"] for c in made["charts"])
    r = await env.http.patch("/v1/outlines/dashboard", json=update, headers=headers)
    out = r.json()
    assert (r.status_code, out["saved"], out["problems"]) == (200, True, []), r.text
    assert [c["title"] for c in out["charts"]][-2:] == ["各渠道毛利占比", "明细"]
