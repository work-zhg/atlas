from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / "deploy/local/observability"
MANIFEST = (ROOT / "deploy/local/70-observability.yaml").read_text()
SCRIPT = (ROOT / "deploy/local/observability.sh").read_text()


def load(name: str) -> Any:
    return yaml.safe_load((FILES / name).read_text())


RULES: list[dict[str, Any]] = [
    rule for group in load("base-rules.yaml")["groups"] for rule in group["rules"]
]
NAMES = [rule["alert"] for rule in RULES]


def test_every_rule_says_how_bad_and_what_happened() -> None:
    assert len(NAMES) == len(set(NAMES))
    for rule in RULES:
        assert rule["labels"]["severity"] in {"critical", "warning"}, rule["alert"]
        said = {"summary", "description", "title_en", "summary_en", "description_en"}
        assert said <= rule["annotations"].keys(), rule["alert"]


def test_every_rule_has_data_that_fires_and_data_that_does_not() -> None:
    fires: set[str] = set()
    quiet: set[str] = set()
    for group in load("base-rules.test.yaml")["tests"]:
        for case in group["alert_rule_test"]:
            expected = case["exp_alerts"]
            (fires if expected else quiet).add(case["alertname"])
            if expected and len(group["input_series"]) > len(expected):
                quiet.add(case["alertname"])
    assert fires == set(NAMES)
    assert quiet == set(NAMES)


def test_inhibit_rules_name_real_alerts() -> None:
    named = {
        match
        for rule in load("alertmanager.yaml")["inhibit_rules"]
        for matcher in rule["source_matchers"] + rule["target_matchers"]
        for match in re.findall(r'^alertname="(.+)"$', matcher)
    }
    assert named
    assert named <= set(NAMES)


def test_every_language_reads_the_same_labels_and_numbers() -> None:
    for rule in RULES:
        said = rule["annotations"]
        for name in ("summary", "description"):
            here, there = (
                sorted(re.findall(r"\{\{ .+? \}\}", text))
                for text in (said[name], said[f"{name}_en"])
            )
            assert here == there, rule["alert"]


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
