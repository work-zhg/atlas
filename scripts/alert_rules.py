from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import yaml
from atlas_monitoring.authoring.builtin import BUILTIN, BUILTIN_WORDS, default_of
from atlas_monitoring.release.rulefile import render
from atlas_monitoring.rules import RuleDef
from atlas_monitoring.rules.live import LiveRule

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "deploy/local/observability/builtin-rules.test.yaml"
EXAMPLES = ROOT / "monitoring/web/src/lib/samples.json"
OPS = uuid5(NAMESPACE_URL, "ops")


def _id(code: str) -> UUID:
    return uuid5(NAMESPACE_URL, code)


def builtin_rules() -> dict[str, Any]:
    lives = [
        LiveRule(_id(b.code), _id("platform"), b.name, b.code, True, 1, "", default_of(b, OPS))
        for b in BUILTIN.values()
    ]
    return dict(yaml.safe_load(render(lives, BUILTIN_WORDS).text))


def example_rules() -> dict[str, Any]:
    examples = {
        key: e
        for key, e in json.loads(EXAMPLES.read_text("utf-8")).items()
        if e["engine"] == "promql"
    }
    lives = [
        LiveRule(_id(key), _id("platform"), key, None, True, 1, "", _defined(key, e))
        for key, e in examples.items()
    ]
    return dict(yaml.safe_load(render(lives, BUILTIN_WORDS).text))


def _defined(name: str, example: Mapping[str, Any]) -> RuleDef:
    condition = {"when": example["when"], "hold_minutes": example["hold"], "channels": [OPS]}
    return RuleDef.model_validate(
        {
            "name": name,
            "query": example["query"],
            "columns": [{"name": "value"}],
            "conditions": [condition],
        }
    )


def _expected(rule: Mapping[str, Any], fires: Mapping[str, Any]) -> dict[str, Any]:
    said, said_en = fires["says"]
    labels = {k: v for k, v in rule["labels"].items() if k not in ("cause", "same_object")}
    given = {k: v for k, v in sorted(fires["labels"].items()) if k != "cause"}
    labels["same_object"] = "".join(f"{k}={v};" for k, v in given.items())
    return {
        "exp_labels": {**labels, **fires["labels"]},
        "exp_annotations": {**rule["annotations"], "summary": said, "summary_en": said_en},
    }


def tests(cases: Mapping[str, Any], rules: Mapping[str, Any]) -> list[dict[str, Any]]:
    by_level = {
        (r["labels"]["builtin"], r["labels"]["severity"]): r
        for group in rules["groups"]
        for r in group["rules"]
        if "alert" in r
    }
    names = {code: r["alert"] for (code, _), r in by_level.items()}
    return [
        {
            "interval": case["interval"],
            "input_series": case["input_series"],
            "alert_rule_test": [
                {
                    "alertname": names[each["rule"]],
                    "eval_time": each["at"],
                    "exp_alerts": [
                        _expected(by_level[each["rule"], one["level"]], one)
                        for one in each["fires"]
                    ],
                }
                for each in case["expect"]
            ],
        }
        for case in cases["tests"]
    ]


def main(out: Path) -> None:
    rules = builtin_rules()
    checks = {
        "rule_files": ["builtin-rules.yaml"],
        "evaluation_interval": "30s",
        "tests": tests(yaml.safe_load(CASES.read_text()), rules),
    }
    files = {
        "builtin-rules.yaml": rules,
        "builtin-rules.test.yaml": checks,
        "example-rules.yaml": example_rules(),
    }
    for name, content in files.items():
        (out / name).write_text(yaml.safe_dump(content, allow_unicode=True, sort_keys=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
