from __future__ import annotations

from pathlib import Path

import yaml
from atlas_base import LOCALES
from atlas_dataplatform.catalog import load_topics
from atlas_dataplatform.outlet import alert_catalog
from atlas_monitoring.business.catalog import Catalog

ROOT = Path(__file__).resolve().parents[2]


def _catalog() -> Catalog:
    return Catalog.model_validate(alert_catalog(load_topics(), "Asia/Shanghai"))


def test_monitoring_accepts_what_the_data_platform_offers() -> None:
    catalog = _catalog()
    metrics = {m.key for table in catalog.tables for m in table.metrics}
    assert metrics == {
        "model_cost",
        "model_calls",
        "model_failures",
        "model_latency",
        "model_tokens",
    }
    found = catalog.find("model_cost")
    assert found is not None and found.metric.gap is not None
    assert {d.key for d in found.table.dimensions} == {"model", "dept", "user", "agent"}


def test_every_name_is_in_every_language() -> None:
    catalog = _catalog()
    said = [c.title for c in catalog.categories]
    for table in catalog.tables:
        said += [d.title for d in table.dimensions]
        for metric in table.metrics:
            said += [metric.title, metric.unit]
            said += [metric.gap.note, metric.gap.link_text] if metric.gap else []
    assert all(words.get(locale) for words in said for locale in LOCALES)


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
