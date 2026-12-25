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
    g.start()
    r = g.admin("GET", "/readyz")
    assert r.status == 503 and r.json()["ready"] is False
    k1 = SigningKey("k-1")
    r = g.get("/atlas/v1/threads", headers=bearer(k1))
    assert r.status == 503 and r.json()["code"] == "KEYS_UNAVAILABLE"
    assert g.get("/atlas-ui/").status == 200
    assert g.post("/llm/v1/messages", headers={"Authorization": "Bearer sk"}).status == 200

    g.publish(k1)
    g.advance(1)
    assert g.admin("GET", "/readyz").status == 200
    assert call(g, k1) == 200
    cached = json.loads(g.cache.read_text())
    assert [k["kid"] for k in cached["keys"]] == ["k-1"]


def test_rotation_unknown_kid_triggers_refetch(fresh: Gateway) -> None:
    g = fresh
    k1, k2 = SigningKey("k-1"), SigningKey("k-2")
    g.publish(k1)
    g.start()
    g.publish(k1, k2)
    r = g.get("/atlas/v1/threads", headers=bearer(k2))
    assert (r.status, r.json()["code"]) == (401, "TOKEN_INVALID")
    assert call(g, k2) == 200 and call(g, k1) == 200
    g.publish(k2)
    assert call(g, k1) == 200
    g.advance(301)
    assert call(g, k1) == 401 and call(g, k2) == 200


def test_unknown_kids_do_not_flood_the_usercenter(gw: Gateway) -> None:
    before = gw.services.fetches
    for _ in range(5):
        assert call(gw, SigningKey("made-up")) == 401
    assert gw.services.fetches == before + 1
    gw.advance(11)
    call(gw, SigningKey("made-up"))
    assert gw.services.fetches == before + 2


def test_restart_without_usercenter_uses_cache(gw: Gateway) -> None:
    assert gw.cache.exists()
    gw.services.jwks = None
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
    assert gw.post(login, body=b'{"password":"good"}').status == 403
    assert gw.admin("GET", "/readyz").status == 200
    assert call(gw, gw.key) == 200


def test_usercenter_issued_tokens_pass_the_gateway(fresh: Gateway) -> None:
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
