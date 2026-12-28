from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from atlas_itest.cluster import Cluster
from atlas_itest.kit import until
from atlas_itest.load import Server
from conftest import MEMBER, Lab

GW = "/mcp/api/v1"
PRESS = Path(__file__).with_name("mcp_press.py")
SECONDS, MORE_MS, READY_S = 60, 100, 120


@pytest.mark.case("MCP-L01")
def test_mcp_l01(lab: Lab, cluster: Cluster, server: Server, kept: Callable[[Any], None]) -> None:
    token = lab.config.tools_token
    tools = f"http://{cluster.address('fake-tools', 'atlas-itest')}:18090"
    member = lab.api(MEMBER)
    mine = member.get(f"{GW}/keys/me")
    fresh = member.post(f"{GW}/keys/{'me/reset' if mine else 'me'}")
    key = {"key": fresh["secret"]}

    def service(what: str, wait_ms: int) -> str:
        body = {
            "kind": "mcp",
            "connection": {
                "url": f"{lab.config.tools_url}/mcp-{wait_ms}ms",
                "transport": "streamable",
            },
            "credential": {"type": "bearer", "secret": token},
            "descriptor": None,
            "name": lab.slug()[:24],
            "display_name": lab.named(what),
            "description": what,
            "visibility": "public",
            "pass_identity": True,
            "selected": [],
        }
        return lab.admin.post(f"{GW}/services", body)["name"]

    fast, slow = service("快的", 50), service("慢的", 10_000)
    through = f"{lab.config.base_url}/mcp/mcp"

    def press(*lanes: dict[str, Any]) -> dict[str, Any]:
        return json.loads(cluster.pressing(PRESS.read_text(), json.dumps(lanes))())

    def lane(name: str, workers: int, seconds: int = SECONDS, **more: str) -> dict[str, Any]:
        return {"name": name, "workers": workers, "seconds": seconds, **more}

    def ready() -> bool:
        try:
            once = [lane(n, 1, 1, url=f"{through}/{n}", **key) for n in (fast, slow)]
            return all(not r["没成"] for r in press(*once)["结果"].values())
        except AssertionError:
            return False

    print(f"{until(ready, READY_S, 5):.0f} 秒后能调用")
    found: dict[str, Any] = {}
    for workers in (10, 30, 60):
        direct = press(lane("直连", workers, 15, url=f"{tools}/mcp-50ms", key=token))
        began = time.time()
        got = press(lane("经网关", workers, url=f"{through}/{fast}", **key))
        found[f"同时 {workers} 个"] = {
            **direct["结果"],
            **got["结果"],
            "加压程序占处理器": got["加压程序占处理器"],
            "MCP 网关": server.peak("atlas-mcpgateway", began),
            **server.summary(began),
        }
        assert server.fine
    began = time.time()
    both = press(
        lane("慢的", 50, url=f"{through}/{slow}", **key),
        lane("快的", 10, url=f"{through}/{fast}", **key),
    )
    found["慢的占满"] = {
        **both["结果"],
        "MCP 网关": server.peak("atlas-mcpgateway", began),
        **server.summary(began),
    }
    status = member.get(f"{GW}/keys/me")["status"]
    kept({**found, "Key": status})
    for name in (fast, slow):
        lab.admin.post(f"{GW}/services/{name}/disable")
    failed = {
        f"{tier} {name}": r["没成"]
        for tier, rows in found.items()
        for name, r in rows.items()
        if isinstance(r, dict) and r.get("没成")
    }
    assert failed == {}
    ten = found["同时 10 个"]
    assert ten["经网关"]["95% ms"] - ten["直连"]["95% ms"] <= MORE_MS
    assert found["慢的占满"]["快的"]["95% ms"] <= 2 * ten["经网关"]["95% ms"]
    assert status == "active"
