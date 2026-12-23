"""公钥环的一生：没有公钥 → 503；用户中心发布 → 拉到并落盘；换钥 → 不认识的 kid 提前拉；
重启时用户中心不在 → 读缓存文件照常验签；reload 不丢公钥和封禁表。"""

from __future__ import annotations

import json
import uuid

from atlas_usercenter.auth.tokens import KeyRing
from atlas_usercenter.settings import UCSettings
from gw_harness import Gateway, SigningKey


def bearer(key: SigningKey, **claims) -> dict[str, str]:
    return {"Authorization": f"Bearer {key.token(**claims)}"}


def call(g: Gateway, key: SigningKey) -> int:
    return g.get("/atlas/v1/threads", headers=bearer(key)).status


def test_no_keys_then_published(fresh: Gateway) -> None:
    g = fresh
    g.start()  # 用户中心还没发布公钥，也没有缓存文件
    r = g.admin("GET", "/readyz")
    assert r.status == 503 and r.json()["ready"] is False
    k1 = SigningKey("k-1")
    r = g.get("/atlas/v1/threads", headers=bearer(k1))
    assert r.status == 503 and r.json()["code"] == "KEYS_UNAVAILABLE"
    # 页面、透传、self_auth 照常
    assert g.get("/atlas-ui/").status == 200
    assert g.post("/llm/v1/messages", headers={"Authorization": "Bearer sk"}).status == 200

    g.publish(k1)
    g.advance(1)  # 没拉成功前每 retry（测试里 1 秒）拉一次
    assert g.admin("GET", "/readyz").status == 200
    assert call(g, k1) == 200
    cached = json.loads(g.cache.read_text())
    assert [k["kid"] for k in cached["keys"]] == ["k-1"]


def test_rotation_unknown_kid_triggers_refetch(fresh: Gateway) -> None:
    g = fresh
    k1, k2 = SigningKey("k-1"), SigningKey("k-2")
    g.publish(k1)
    g.start()
    # 用户中心先发布新公钥，再用它签
    g.publish(k1, k2)
    r = g.get("/atlas/v1/threads", headers=bearer(k2))
    assert (r.status, r.json()["code"]) == (401, "TOKEN_INVALID")  # 本次 401，后台提前拉一次
    assert call(g, k2) == 200 and call(g, k1) == 200
    # 撤掉旧钥：下一次定时拉（测试里 300 秒）之后，用它签的令牌失效
    g.publish(k2)
    assert call(g, k1) == 200
    g.advance(301)
    assert call(g, k1) == 401 and call(g, k2) == 200


def test_unknown_kids_do_not_flood_the_usercenter(gw: Gateway) -> None:
    before = gw.services.fetches
    for _ in range(5):
        assert call(gw, SigningKey("made-up")) == 401
    assert gw.services.fetches == before + 1  # 间隔（10 秒）内只提前拉一次
    gw.advance(11)
    call(gw, SigningKey("made-up"))
    assert gw.services.fetches == before + 2


def test_restart_without_usercenter_uses_cache(gw: Gateway) -> None:
    assert gw.cache.exists()
    gw.services.jwks = None  # 宿主机重启时用户中心还没起来
    gw.start()
    r = gw.admin("GET", "/readyz")
    assert r.status == 200 and r.json()["ready"] is True
    assert call(gw, gw.key) == 200


def test_reload_keeps_keys_and_bans(gw: Gateway) -> None:
    login = "/uc/api/v1/auth/login"
    for _ in range(3):
        assert gw.post(login, body=b'{"password":"bad"}').status == 401
    assert gw.post(login, body=b'{"password":"good"}').status == 403
    gw.cache.unlink()
    gw.services.jwks = None
    gw.reload()
    # 公钥和封禁表在共享内存里，reload 不丢
    assert gw.post(login, body=b'{"password":"good"}').status == 403
    assert gw.admin("GET", "/readyz").status == 200
    assert call(gw, gw.key) == 200


def test_usercenter_issued_tokens_pass_the_gateway(fresh: Gateway) -> None:
    """契约：用户中心真正签出来的令牌和公钥集，网关认（alg、kid、iss、aud、sub、tid、mcp）。"""
    ring = KeyRing(UCSettings(jwt_signing_key="", jwt_published_keys=""))
    g = fresh
    g.services.jwks = json.dumps(ring.jwks())
    g.start()
    user, tenant = uuid.uuid4(), uuid.uuid4()
    token = ring.issue(user, tenant, uuid.uuid4(), False)
    r = g.get("/atlas/v1/threads", headers={"Authorization": f"Bearer {token}"})
    assert r.status == 200, r.body
    h = r.json()["headers"]
    assert (h["x-uid"], h["x-tenant-id"]) == (str(user), str(tenant))
    must_change = ring.issue(user, tenant, None, True)
    r = g.get("/atlas/v1/threads", headers={"Authorization": f"Bearer {must_change}"})
    assert r.status == 403 and r.json()["code"] == "PASSWORD_CHANGE_REQUIRED"
