"""运维命令 bootstrap：按清单建密钥并写上调用方（幂等）。新环境一次做完，不用一个个在 kms-ui 里点。

清单是 JSON（kubectl exec -i … -- python -m atlas_kms bootstrap - < keys.json）：

    [
      {"code": "model.account", "purpose": "供应商账号的 API Key",
       "callers": {"model-gateway": ["encrypt", "decrypt", "rewrap"], "llm": ["decrypt"]}}
    ]

★ 只加不减：没有的密钥建上，密钥上缺的调用方、操作补上；清单里没写的不去掉（去掉要在 kms-ui 里做）。
★ 运维命令建的密钥不在用户中心登记数据对象（没有「建的人」）：只能靠「全部密钥」的级别管。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .access import GrantService, Operation
from .audit import AuditAction, AuditLog, RequestMeta
from .db.types import utcnow
from .errors import Invalid
from .wiring import Kms

__all__ = ["BootstrapReport", "bootstrap", "parse_manifest"]


@dataclass
class BootstrapReport:
    created: list[str] = field(default_factory=list)
    granted: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    unchanged: list[str] = field(default_factory=list)


def parse_manifest(text: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Invalid("BAD_MANIFEST", f"清单不是 JSON：{exc}") from exc
    if not isinstance(data, list):
        raise Invalid("BAD_MANIFEST", "清单要是一个数组")
    out = []
    for i, item in enumerate(data):
        if not isinstance(item, dict) or not item.get("code"):
            raise Invalid("BAD_MANIFEST", f"第 {i + 1} 项要有 code")
        callers = item.get("callers") or {}
        try:
            parsed = {str(c): [Operation(o) for o in ops] for c, ops in callers.items()}
        except (ValueError, AttributeError, TypeError) as exc:
            raise Invalid("BAD_MANIFEST", f"{item['code']} 的调用方写得不对：{exc}") from exc
        out.append(
            {
                "code": str(item["code"]),
                "purpose": str(item.get("purpose") or ""),
                "callers": parsed,
            }
        )
    return out


async def bootstrap(kms: Kms, manifest: list[dict[str, Any]]) -> BootstrapReport:
    report = BootstrapReport()
    meta = RequestMeta(
        actor_name="运维命令 bootstrap", request_id="cli-bootstrap", instance=kms.settings.instance
    )
    for item in manifest:
        async with kms.sessions() as s:
            audit = AuditLog(s)
            grants = GrantService(s)
            key = await kms.keys(s).by_code(item["code"])
            if key is None:
                if not any(item["callers"].values()):
                    raise Invalid("NO_CALLERS", f"{item['code']}：至少写一个调用方")
                now = utcnow()
                key = await kms.lifecycle(s).create(item["code"], item["purpose"], None, now)
                added, _ = await grants.replace(key.key_uuid, item["callers"], None)
                audit.record(
                    meta,
                    AuditAction.KEY_CREATE,
                    key_uuid=key.key_uuid,
                    key_code=key.code,
                    version=1,
                    params={
                        "purpose": key.purpose,
                        "callers": {c: [o.value for o in ops] for c, ops in added.items()},
                    },
                    at=now,
                )
                report.created.append(key.code)
            else:
                changed: dict[str, list[str]] = {}
                for caller, ops in item["callers"].items():
                    added_ops = await grants.grant(key.key_uuid, caller, ops, None)
                    if added_ops:
                        changed[caller] = [o.value for o in added_ops]
                        audit.record(
                            meta,
                            AuditAction.GRANT,
                            key_uuid=key.key_uuid,
                            key_code=key.code,
                            params={"caller": caller, "ops": changed[caller]},
                        )
                if changed:
                    report.granted[key.code] = changed
                else:
                    report.unchanged.append(key.code)
            await s.commit()
    return report
