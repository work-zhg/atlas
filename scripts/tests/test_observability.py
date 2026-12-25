"""指标、告警、日志的部署清单（deploy/local/70-observability.yaml 和 observability/）。

规则算得对不对、模板渲染得出来吗，由 `make alerts-check` 查（要 Docker）。
这里保证：每条规则都配了该响和不该响的假数据；几处要一致的没有各写各的。
"""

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
        assert rule["annotations"]["summary"], rule["alert"]


def test_every_rule_has_data_that_fires_and_data_that_does_not() -> None:
    """不该响的：要么那一刻一条都没有，要么同一份假数据里放了更多对象、只响了其中几个。"""
    fires: set[str] = set()
    quiet: set[str] = set()
    for group in load("base-rules.test.yaml")["tests"]:
        for case in group["alert_rule_test"]:
            expected = case["exp_alerts"]
            (fires if expected else quiet).add(case["alertname"])
            # 假数据里的对象比响的多
            if expected and len(group["input_series"]) > len(expected):
                quiet.add(case["alertname"])
    assert fires == set(NAMES)
    assert quiet == set(NAMES)


def test_inhibit_rules_name_real_alerts() -> None:
    """规则改了名字，压住重复的那几条就悄悄不管用了。"""
    named = {
        match
        for rule in load("alertmanager.yaml")["inhibit_rules"]
        for matcher in rule["source_matchers"] + rule["target_matchers"]
        for match in re.findall(r'^alertname="(.+)"$', matcher)
    }
    assert named
    assert named <= set(NAMES)


def test_payload_of_every_bot_is_yaml() -> None:
    """★ observability.sh 把它填进 alertmanager.yaml：引号断了，Alertmanager 起不来。"""
    payloads = re.findall(r'payload="(.+)" ;;', SCRIPT)
    assert len(payloads) == 2
    for payload in payloads:
        text = (FILES / "alertmanager.yaml").read_text()
        assert text.count("__OPS_PAYLOAD__") == 1
        filled = yaml.safe_load(text.replace("__OPS_PAYLOAD__", payload.replace('\\"', '"')))
        (ops,) = (r for r in filled["receivers"] if r["name"] == "ops")
        assert '{{ template "ops.text" . }}' in str(ops["webhook_configs"][0]["payload"])


def test_no_bot_still_has_every_receiver() -> None:
    """没配机器人时 observability.sh 只留到 `- name: ops` 那一行。"""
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
    """★ 发布前用镜像里的 promtool 检查规则；两边版本不同，会有检查通过、Prometheus 却不认的。"""
    dockerfile = (ROOT / "docker/service/Dockerfile").read_text()
    checks = re.findall(r"^ARG PROMETHEUS=([\d.]+)$", dockerfile, re.MULTILINE)
    runs = re.findall(r"prom/prometheus:v([\d.]+)@", MANIFEST)
    assert len(checks) == len(runs) == 1
    assert checks == runs
