from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import yaml

from ..configs import Definition, alert_expression

__all__ = ["ORIGIN", "REVISION_RULE", "RuleFile", "render"]

REVISION_RULE = "biz_rules_revision"
ORIGIN = "business"


@dataclass(frozen=True)
class RuleFile:
    revision: str
    text: str


def render(definitions: Mapping[UUID, Definition]) -> RuleFile:
    groups = [
        {
            "name": f"biz/{config_uuid}",
            "rules": [_rule(config_uuid, d, i) for i in range(len(d.rules))],
        }
        for config_uuid, d in sorted(definitions.items())
    ]
    revision = hashlib.sha256(json.dumps(groups, ensure_ascii=False).encode()).hexdigest()[:16]
    mark = {"record": REVISION_RULE, "expr": "vector(1)", "labels": {"revision": revision}}
    body = {"groups": [{"name": "biz-revision", "rules": [mark]}, *groups]}
    text = yaml.safe_dump(body, allow_unicode=True, sort_keys=False, width=1000)
    return RuleFile(revision, f"# 由监控告警平台生成，不要手改：下一次发布会整份覆盖\n{text}")


def _rule(config_uuid: UUID, definition: Definition, index: int) -> dict[str, Any]:
    rule = definition.rules[index]
    out: dict[str, Any] = {
        "alert": definition.name,
        "expr": alert_expression(definition, rule, config_uuid),
    }
    if rule.hold_minutes:
        out["for"] = f"{rule.hold_minutes}m"
    out["labels"] = {"origin": ORIGIN, "config": str(config_uuid), "rule": rule.id}
    return out
