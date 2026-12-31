from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import view_lake
import yaml
from atlas_base import LOCALES
from atlas_dataplatform.catalog import load_topics
from atlas_dataplatform.views.definition import definitions
from atlas_dataplatform.warehouse import ReaderRole
from atlas_dataviews import (
    Asker,
    DataView,
    GrantedPermit,
    LocalGate,
    ViewCatalog,
    ViewKind,
    ViewQueries,
)
from atlas_monitoring.rules.syntax import ColumnKind, parse
from atlas_monitoring.settings import MonitoringSettings
from atlas_report.settings import ReportSettings

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "monitoring/skill/package/references/choose-alert.md"
EXAMPLES = ROOT / "monitoring/web/src/lib/samples.json"
STARTS = ROOT / "report/web/src/lib/starts.json"


@pytest.fixture(scope="module")
def views() -> dict[str, DataView]:
    return {v.name: v for v in definitions(load_topics().files)}


def _samples() -> list[str]:
    text = SKILL.read_text("utf-8")
    fenced = re.findall(r"```sql\n(.+?)```", text, re.DOTALL)
    return [*fenced, *re.findall(r'"query": "(SELECT .+?)"', text)]


def test_the_views_in_unit_tests_are_like_the_real_ones(views: dict[str, DataView]) -> None:
    for fake in view_lake.VIEWS.values():
        real = views[fake.name]
        assert (real.kind, real.date_column) == (fake.kind, fake.date_column)
        types = {c.name: c.type for c in real.columns}
        assert {c.name: c.type for c in fake.columns}.items() <= types.items(), fake.name


def test_every_view_speaks_every_language(views: dict[str, DataView]) -> None:
    for view in views.values():
        for words in (view.title, view.about, *(c.title for c in view.columns)):
            assert all(words.get(locale) for locale in LOCALES), (view.name, words)


async def test_sql_in_the_skill_runs_on_the_real_views(views: dict[str, DataView]) -> None:
    lake = view_lake.Lake(views=views)
    queries = ViewQueries(
        lake,
        ViewCatalog(lake),
        LocalGate(total=lambda: 1, each=lambda: 1, wait_s=lambda: 1),
    )
    samples = _samples()
    assert len(samples) >= 2
    asker = Asker(view_lake.NORTH, "u", False)
    for sql in samples:
        checked = await queries.check(sql, asker, GrantedPermit())
        assert {v.kind for v in checked.views} == {ViewKind.TENANT}, sql


async def test_examples_on_the_page_run_on_the_real_views(views: dict[str, DataView]) -> None:
    lake = view_lake.Lake(views=views)
    queries = ViewQueries(
        lake,
        ViewCatalog(lake),
        LocalGate(total=lambda: 1, each=lambda: 1, wait_s=lambda: 1),
    )
    asker = Asker(view_lake.PLATFORM, "u", True)
    examples = [e for e in json.loads(EXAMPLES.read_text("utf-8")).values() if e["engine"] == "sql"]
    assert len(examples) >= 10
    for example in examples:
        checked = await queries.check(example["query"], asker, GrantedPermit())
        parse(example["when"], dict.fromkeys(checked.columns, ColumnKind.NUMBER))


async def test_queries_a_new_dataset_starts_with_run_on_the_real_views(
    views: dict[str, DataView],
) -> None:
    lake = view_lake.Lake(views=views)
    queries = ViewQueries(
        lake,
        ViewCatalog(lake),
        LocalGate(total=lambda: 1, each=lambda: 1, wait_s=lambda: 1),
    )
    asker = Asker(view_lake.PLATFORM, "u", True)
    starts = json.loads(STARTS.read_text("utf-8"))
    assert starts.keys() == views.keys()
    for name, start in starts.items():
        metrics = ", ".join(f"{expr} AS {code}" for code, expr in start["metrics"].items())
        checked = await queries.check(
            f"SELECT {metrics} FROM ({start['query']}) AS t", asker, GrantedPermit()
        )
        assert list(checked.columns) == list(start["metrics"]), name


def test_accounts_the_data_platform_makes_are_the_ones_used() -> None:
    assert ReportSettings.model_fields["views_account"].default == ReaderRole.REPORT.account
    assert MonitoringSettings.model_fields["views_account"].default == ReaderRole.ALERT.account


def test_readers_can_reach_the_warehouse() -> None:
    text = (ROOT / "deploy/local/60-starrocks.yaml").read_text("utf-8")
    (policy,) = (d for d in yaml.safe_load_all(text) if d and d["kind"] == "NetworkPolicy")
    apps = {
        app
        for rule in policy["spec"]["ingress"]
        if {"protocol": "TCP", "port": 9030} in rule.get("ports", [])
        for peer in rule["from"]
        for match in peer.get("podSelector", {}).get("matchExpressions", [])
        for app in match["values"]
    }
    assert {"atlas-dataplatform", "atlas-report", "atlas-monitoring"} <= apps
