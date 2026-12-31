from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import yaml
from atlas_monitoring.authoring.builtin import BUILTIN
from atlas_monitoring.rules import Level
from atlas_report.presets.host_container import DISK_LINE, MEMORY_LINE

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from alert_rules import builtin_rules  # noqa: E402

FILES = ROOT / "deploy/local/observability"
MANIFEST = (ROOT / "deploy/local/70-observability.yaml").read_text()
SCRIPT = (ROOT / "deploy/local/observability.sh").read_text()


def load(name: str) -> Any:
    return yaml.safe_load((FILES / name).read_text())


RULES: list[dict[str, Any]] = [
    rule for group in builtin_rules()["groups"] for rule in group["rules"] if "alert" in rule
]


def test_every_rule_has_data_that_fires_and_data_that_does_not() -> None:
    fires: set[str] = set()
    quiet: set[str] = set()
    for group in load("builtin-rules.test.yaml")["tests"]:
        for case in group["expect"]:
            expected = case["fires"]
            (fires if expected else quiet).add(case["rule"])
            if expected and len(group["input_series"]) > len(expected):
                quiet.add(case["rule"])
    assert fires == set(BUILTIN)
    assert quiet == set(BUILTIN)


def test_inhibit_rules_name_real_alerts() -> None:
    named = {
        match
        for rule in load("alertmanager.yaml")["inhibit_rules"]
        for matcher in rule["source_matchers"] + rule["target_matchers"]
        for match in re.findall(r'^builtin="(.+)"$', matcher)
    }
    assert named
    assert named <= set(BUILTIN)


def test_routes_and_inhibitions_use_labels_the_rules_have() -> None:
    config = load("alertmanager.yaml")
    known = {label for rule in RULES for label in rule["labels"]} | {"service"}
    used = {label for rule in config["inhibit_rules"] for label in rule["equal"]}
    used |= {*config["route"]["group_by"]}
    used |= {label for route in config["route"]["routes"] for label in route.get("group_by", [])}
    assert used <= known


def test_lines_on_the_board_match_the_rules() -> None:
    lines = {
        code: float(when.rsplit(" ", 1)[1])
        for code in ("memory_usage", "disk_usage")
        for when, level, _ in BUILTIN[code].conditions
        if level is Level.WARNING
    }
    assert lines == {"memory_usage": 100 * MEMORY_LINE, "disk_usage": 100 * DISK_LINE}


def test_payload_of_every_bot_is_yaml() -> None:
    payloads = re.findall(r'payload="(.+)" ;;', SCRIPT)
    assert len(payloads) == 2
    for payload in payloads:
        text = (FILES / "alertmanager.yaml").read_text()
        assert text.count("__OPS_PAYLOAD__") == 1
        filled = yaml.safe_load(text.replace("__OPS_PAYLOAD__", payload.replace('\\"', '"')))
        (ops,) = (r for r in filled["receivers"] if r["name"] == "ops")
        assert '{{ template "ops.text.${locale}" . }}' in str(ops["webhook_configs"][0]["payload"])


def test_no_bot_still_has_every_receiver() -> None:
    text = (FILES / "alertmanager.yaml").read_text()
    kept = yaml.safe_load(text[: text.index("  - name: ops\n") + len("  - name: ops\n")])
    assert [r["name"] for r in kept["receivers"]] == ["platform", "ops"]


def test_script_fills_every_blank() -> None:
    blanks = set(re.findall(r"__[A-Z_]+__", MANIFEST)) - {"__xxx__"}
    assert blanks == {b for b in blanks if f"s#{b}#" in SCRIPT}


def test_images_are_pinned_by_digest() -> None:
    images = re.findall(r"^\s*image: (\S+)$", MANIFEST, re.MULTILINE)
    assert images
    assert [i for i in images if not re.search(r":v?\d[^@]*@sha256:[0-9a-f]{64}$", i)] == []


def test_same_prometheus_checks_and_runs_the_rules() -> None:
    dockerfile = (ROOT / "docker/service/Dockerfile").read_text()
    checks = re.findall(r"^ARG PROMETHEUS=([\d.]+)$", dockerfile, re.MULTILINE)
    runs = re.findall(r"prom/prometheus:v([\d.]+)@", MANIFEST)
    assert len(checks) == len(runs) == 1
    assert checks == runs
