"""系统参数（params.py）：存在网关自己的库里，运营中心经 /ops/v1/configs 改，不用重启就生效。"""

from __future__ import annotations

import httpx
import pytest
from gw_kit import Gateway, fake_connector, ops_call
from test_gateway import never, register
from websockets.exceptions import ConnectionClosed


async def _set(gw: Gateway, key: str, value: object) -> httpx.Response:
    entry = (await ops_call(gw, "GET", f"/ops/v1/configs/{key}")).json()
    return await ops_call(
        gw, "PUT", f"/ops/v1/configs/{key}", {"value": value, "expected_version": entry["version"]}
    )


async def test_ops_configs_only_answer_the_ops_center(gateway: Gateway) -> None:
    async with httpx.AsyncClient(base_url=gateway.url, trust_env=False) as client:
        assert (await client.get("/ops/v1/configs")).status_code == 401

    listed = {c["key"]: c for c in (await ops_call(gateway, "GET", "/ops/v1/configs")).json()}
    assert listed["connector.min_version"]["restart"] is False
    assert listed["link.max_message_bytes"]["restart"] is True
    # 部署配置不在里面：连库、Redis、令牌、本 Pod 的地址
    assert not {"database_url", "redis_url", "internal_token", "instance_url"} & set(listed)


async def test_min_version_change_applies_to_new_connections_without_restart(
    gateway: Gateway,
) -> None:
    live = gateway.app.state.live
    r = await _set(gateway, "connector.min_version", "2.0")
    assert r.status_code == 200, r.text
    assert await live.refresh()

    with pytest.raises(ConnectionClosed) as info:
        async with fake_connector(gateway, never, version="1.0.0"):
            pass
    assert info.value.rcvd.code == 4426
    assert "最低 2.0" in info.value.rcvd.reason

    # 恢复默认：库里的值清掉，刷新后回到代码默认值，旧连接器又能连上
    assert (await _set(gateway, "connector.min_version", None)).status_code == 200
    assert await live.refresh()
    async with fake_connector(gateway, never, version="1.0.0") as (_, _, welcome):
        assert welcome["t"] == "welcome"


async def test_bad_values_are_refused(gateway: Gateway) -> None:
    r = await _set(gateway, "connector.min_version", "latest")
    assert r.status_code == 422, r.text


async def test_public_url_change_applies_to_next_registration(gateway: Gateway) -> None:
    assert (await register(gateway))["endpoints"]["m1"] == ("https://atlas.example/device-api/u/m1")
    r = await _set(gateway, "gateway.public_url", "https://atlas.example/device")
    assert r.status_code == 200, r.text
    assert await gateway.app.state.live.refresh()
    assert (await register(gateway))["endpoints"]["m1"] == "https://atlas.example/device/u/m1"
