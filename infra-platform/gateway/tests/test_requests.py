"""安全回归：一个请求进来，网关怎么处理（真配置 + 真 Lua，进程里跑，见 gw_harness）。

覆盖设计里的几条线：边界（清头、畸形路径、禁区段、默认拒绝）、认证（JWT、CSRF、改密限制）、
路由（去前缀、Host、旧路径、跳转）、转发档位（SSE 不缓冲、WebSocket、请求体上限）、
透传站点、80 端口、登录失败封禁。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from pathlib import Path

import pytest
from gw_harness import ATLAS, CLIENT_IP, LANGFUSE, Gateway, Resp, SigningKey
from prometheus_client.parser import text_string_to_metric_families as parse_metrics

ORIGIN = f"https://{ATLAS}"
CSRF = "c" * 32


def cookie(token: str, csrf: str | None = CSRF) -> str:
    return f"uc_access={token}" + (f"; uc_csrf={csrf}" if csrf else "")


def assert_error(r: Resp, status: int, code: str) -> dict:
    assert r.status == status, (r.status, r.body[:300])
    body = r.json()
    assert body["code"] == code, body
    assert re.fullmatch(r"[0-9a-f]{32}", body["request_id"]), body
    assert body["message"] and set(body) == {"code", "message", "details", "request_id"}
    assert body["details"] == {}, "没有明细也要给空对象，不能是空数组或缺着"
    return body


# ─────────────────────────────────────────────── 边界


def test_forged_identity_headers_scrubbed_on_public_route(gw: Gateway) -> None:
    forged = {
        "X-Uid": "evil",
        "X-Tenant-Id": "evil",
        "X-Auth-Uid": "evil",
        "X-Caller-App": "evil",
        "X-Ops-Signature": "evil",
        "X-Ops-Operator": "evil",
        "X-Forwarded-For": "6.6.6.6",
        "X-Other-Ops": "keep",
    }
    r = gw.get("/atlas-ui/threads", headers=forged)
    assert r.status == 200, r.body
    echo = r.json()
    h = echo["headers"]
    for name in (
        "x-uid",
        "x-tenant-id",
        "x-auth-uid",
        "x-caller-app",
        "x-ops-signature",
        "x-ops-operator",
    ):
        assert name not in h, (name, h)
    assert h["x-other-ops"] == "keep"
    assert h["x-forwarded-for"] == h["x-real-ip"] == CLIENT_IP
    assert echo["host"] == "atlas-ui.internal.techstz.com"
    assert echo["uri"] == "/atlas-ui/threads"


@pytest.mark.parametrize(
    "path",
    [
        "/atlas/v1/..%252finternal/keys",
        "/atlas/v1/a%5cb",
        "/atlas/v1/a\\b",
        "/atlas/v1/%2e%2e/internal/x",
        "/atlas-ui/a%0Ab",
        "/atlas/v1/a%00b",
    ],
)
def test_malformed_path_is_400(gw: Gateway, path: str) -> None:
    assert_error(gw.get(path), 400, "INVALID_PATH")


def test_percent_in_query_is_fine(gw: Gateway) -> None:
    r = gw.get("/atlas-ui/search?q=100%25&x=%5c")
    assert r.status == 200
    assert r.json()["uri"] == "/atlas-ui/search?q=100%25&x=%5c"


@pytest.mark.parametrize(
    "path",
    [
        "/atlas/ops/v1/tenants",
        "/atlas-api/ops/v1/tenants",
        "/uc/api/open/v1/users",
        "/atlas/v1/x/internal/y",
        "/atlas/v1/x/%69nternal/y",
        "/atlas/v1/a/../internal/y",
        "/knowledge/OPS/v1/jobs",
        "/opscenter/api/systems/mcp/ops/configs",
        # 应用取客户端 Key 原文的接口（模型平台）
        "/model-gateway/api/v1/keys/clients/Agent/a1/credential",
        "/model-gateway/api/v1/keys/%63lients/Agent/a1",
    ],
)
def test_forbidden_segments_are_404(gw: Gateway, path: str) -> None:
    assert_error(gw.get(path), 404, "NOT_FOUND")


def test_forbidden_word_at_path_end_is_not_forbidden(gw: Gateway) -> None:
    # Atlas 的接管接口 /v1/runs/{id}/takeovers/{id}/open：以禁区词结尾，照常走认证
    assert_error(gw.post("/atlas/v1/runs/r1/takeovers/a1/open"), 401, "UNAUTHENTICATED")


@pytest.mark.parametrize(
    "path", ["/minio/", "/llm/healthz", "/device/internal/x", "/nope", "/uc-ui-x/"]
)
def test_unregistered_is_404(gw: Gateway, path: str) -> None:
    assert_error(gw.get(path), 404, "NOT_FOUND")


def test_root_redirect_and_bare_ui_root(gw: Gateway) -> None:
    r = gw.get("/")
    assert (r.status, r.header("location")) == (302, "/atlas-ui")
    # 不带斜杠的前端根原样转给前端（它把 /atlas-ui/ 跳到这里；网关再 301 回去就成了死循环）
    r = gw.get("/atlas-ui?x=1")
    assert r.status == 200 and r.json()["uri"] == "/atlas-ui?x=1"
    assert r.json()["host"] == "atlas-ui.internal.techstz.com"
    # 首页的数据：站内点回首页时取它
    r = gw.get("/atlas-ui.txt?_rsc=1")
    assert r.status == 200 and r.json()["uri"] == "/atlas-ui.txt?_rsc=1"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("/atlas", "/atlas-ui"),
        ("/atlas/threads/1?x=1", "/atlas-ui/threads/1?x=1"),
        ("/uc/login?next=/atlas", "/uc-ui/login?next=/atlas"),
        ("/teamflow/processes", "/teamflow-ui/processes"),
    ],
)
def test_old_page_paths_redirect(gw: Gateway, old: str, new: str) -> None:
    r = gw.get(old)
    assert (r.status, r.header("location")) == (301, new)


# ─────────────────────────────────────────────── 认证


def test_no_token_is_401(gw: Gateway) -> None:
    assert_error(gw.get("/atlas/v1/threads"), 401, "UNAUTHENTICATED")


def test_cookie_get_forwards_identity(gw: Gateway) -> None:
    sub, tid = str(uuid.uuid4()), str(uuid.uuid4())
    token = gw.key.token(sub=sub, tid=tid)
    r = gw.get("/atlas/v1/threads?limit=5", headers={"Cookie": cookie(token), "X-Uid": "evil"})
    assert r.status == 200, r.body
    echo = r.json()
    h = echo["headers"]
    assert echo["uri"] == "/v1/threads?limit=5"
    assert echo["host"] == "atlas.internal.techstz.com"
    assert (h["x-uid"], h["x-tenant-id"], h["x-caller-app"]) == (sub, tid, "gateway")
    assert "cookie" not in h and "authorization" not in h and "x-auth-uid" not in h
    assert h["x-forwarded-host"] == ATLAS and h["x-forwarded-proto"] == "https"
    assert re.fullmatch(r"[0-9a-f]{32}", h["x-request-id"])


def test_bearer_write_needs_no_csrf(gw: Gateway) -> None:
    r = gw.post("/atlas/v1/threads/t1/runs", headers={"Authorization": f"Bearer {gw.key.token()}"})
    assert r.status == 200, r.body
    assert "authorization" not in r.json()["headers"]


def test_cookie_write_csrf(gw: Gateway) -> None:
    token = gw.key.token()
    url = "/atlas/v1/threads/t1/runs"
    ok = {"Cookie": cookie(token), "X-UC-CSRF": CSRF, "Origin": ORIGIN}
    assert gw.post(url, headers=ok).status == 200
    assert gw.post(url, headers={**ok, "Origin": "https://evil.test"}).status == 403
    assert_error(
        gw.post(url, headers={k: v for k, v in ok.items() if k != "X-UC-CSRF"}), 403, "CSRF_FAILED"
    )
    assert_error(gw.post(url, headers={**ok, "X-UC-CSRF": "d" * 32}), 403, "CSRF_FAILED")
    assert_error(gw.post(url, headers={**ok, "Cookie": cookie(token, None)}), 403, "CSRF_FAILED")
    no_origin = {k: v for k, v in ok.items() if k != "Origin"}
    assert_error(gw.post(url, headers=no_origin), 403, "CSRF_FAILED")
    assert gw.post(url, headers={**no_origin, "Sec-Fetch-Site": "same-origin"}).status == 200
    assert gw.post(url, headers={**no_origin, "Sec-Fetch-Site": "cross-site"}).status == 403


@pytest.mark.parametrize(
    ("claims", "code"),
    [
        ({"exp": int(time.time()) - 100}, "TOKEN_EXPIRED"),
        ({"iss": "someone-else"}, "TOKEN_INVALID"),
        ({"aud": "other"}, "TOKEN_INVALID"),
        ({"sub": "not-a-uuid"}, "TOKEN_INVALID"),
        ({"tid": "x\r\nX-Uid: evil"}, "TOKEN_INVALID"),
        ({"nbf": int(time.time()) + 600}, "TOKEN_INVALID"),
        ({"exp": "soon"}, "TOKEN_INVALID"),
    ],
)
def test_bad_claims(gw: Gateway, claims: dict, code: str) -> None:
    r = gw.get("/atlas/v1/threads", headers={"Authorization": f"Bearer {gw.key.token(**claims)}"})
    assert_error(r, 401, code)


def test_clock_skew_and_audience_list(gw: Gateway) -> None:
    for claims in ({"exp": int(time.time()) - 10}, {"aud": ["x", "atlas-gateway"]}):
        r = gw.get(
            "/atlas/v1/threads", headers={"Authorization": f"Bearer {gw.key.token(**claims)}"}
        )
        assert r.status == 200, (claims, r.body)


def test_algorithm_confusion_and_forged_signature(gw: Gateway) -> None:
    good = gw.key.token()
    h, p, _ = good.split(".")

    def b64(d: bytes) -> str:
        return base64.urlsafe_b64encode(d).rstrip(b"=").decode()

    none_hdr = b64(json.dumps({"alg": "none", "kid": "k-1"}).encode())
    hs_hdr = b64(json.dumps({"alg": "HS256", "kid": "k-1"}).encode())
    hs_sig = b64(
        hmac.new(gw.key.jwk()["x"].encode(), f"{hs_hdr}.{p}".encode(), hashlib.sha256).digest()
    )
    other = SigningKey("k-1").token()  # 同一个 kid，别人的私钥
    tampered = f"{h}.{b64(json.dumps({'sub': str(uuid.uuid4())}).encode())}.{good.split('.')[2]}"
    for token in (
        f"{none_hdr}.{p}.",
        f"{hs_hdr}.{p}.{hs_sig}",
        other,
        tampered,
        "abc",
        "a.b.c",
        good + "x",
    ):
        r = gw.get("/atlas/v1/threads", headers={"Authorization": f"Bearer {token}"})
        assert_error(r, 401, "TOKEN_INVALID")


def test_non_bearer_authorization_does_not_fall_back_to_cookie(gw: Gateway) -> None:
    r = gw.get(
        "/atlas/v1/threads",
        headers={"Authorization": "Basic YTpi", "Cookie": cookie(gw.key.token())},
    )
    assert_error(r, 401, "TOKEN_INVALID")


def test_must_change_password(gw: Gateway) -> None:
    auth = {"Authorization": f"Bearer {gw.key.token(mcp=True)}"}
    assert_error(gw.get("/atlas/v1/threads", headers=auth), 403, "PASSWORD_CHANGE_REQUIRED")
    r = gw.get("/uc/api/v1/me/apps", headers=auth)
    assert r.status == 200 and r.json()["uri"] == "/api/v1/me/apps"


# ─────────────────────────────────────────────── 路由与转发


def test_passthrough_keeps_cookie_and_drops_identity(gw: Gateway) -> None:
    r = gw.post("/uc/api/v1/auth/refresh", headers={"Cookie": "uc_refresh=rt", "X-Uid": "evil"})
    assert r.status == 200
    echo = r.json()
    assert echo["uri"] == "/api/v1/auth/refresh" and echo["host"] == "uc.internal.techstz.com"
    assert echo["headers"]["cookie"] == "uc_refresh=rt"
    assert "x-uid" not in echo["headers"] and "x-caller-app" not in echo["headers"]


def test_login_passthrough_returns_upstream_cookie(gw: Gateway) -> None:
    r = gw.post("/uc/api/v1/auth/login", body=b'{"password":"good"}')
    assert r.status == 200 and "uc_access=tok" in (r.header("set-cookie") or "")


def test_self_auth_keeps_key(gw: Gateway) -> None:
    r = gw.post(
        "/llm/v1/messages", headers={"Authorization": "Bearer sk-atlas-xyz", "X-Uid": "evil"}
    )
    echo = r.json()
    assert echo["uri"] == "/v1/messages" and echo["host"] == "llm.internal.techstz.com"
    assert echo["headers"]["authorization"] == "Bearer sk-atlas-xyz"
    assert "x-uid" not in echo["headers"]
    assert (
        gw.post("/mcp/mcp/serpapi", headers={"Authorization": "Bearer mk-1"}).json()["uri"]
        == "/mcp/serpapi"
    )


def test_legacy_names_and_paths(gw: Gateway) -> None:
    auth = {"Authorization": f"Bearer {gw.key.token()}"}
    for path, uri, host in (
        ("/atlas-api/v1/threads", "/v1/threads", "atlas"),
        ("/atlas-knowledge-api/v1/datasets", "/v1/datasets", "knowledge"),
        ("/mcp-gateway-api/api/v1/services", "/api/v1/services", "mcp"),
        ("/skill-api/api/v1/skills", "/api/v1/skills", "skill"),
    ):
        echo = gw.get(path, headers=auth).json()
        assert (echo["uri"], echo["host"]) == (uri, f"{host}.internal.techstz.com"), path
    for path in ("/v1/previews/tok/index.html", "/atlas/v1/previews/tok/index.html"):
        echo = gw.get(path).json()  # 预览站点：public，不要令牌
        assert echo["uri"] == "/v1/previews/tok/index.html"
    assert gw.get("/device-api/pair?code=1").json()["uri"] == "/pair?code=1"
    assert gw.get("/device/u/up-1/v1/messages").json()["uri"] == "/u/up-1/v1/messages"


def test_sse_is_not_buffered(gw: Gateway) -> None:
    events = gw.location("/atlas/v1/threads/t1/events")
    assert events["proxy_buffering"] == ["off"] and events["proxy_read_timeout"] == ["1h"]
    r = gw.get(
        "/atlas/v1/threads/t1/events?after_seq=3", headers={"Cookie": cookie(gw.key.token())}
    )
    assert r.json()["uri"] == "/v1/threads/t1/events?after_seq=3"
    # 普通接口照常缓冲
    assert "proxy_buffering" not in gw.location("/atlas/v1/threads/t1/runs")


def test_websocket_only_on_declared_route(gw: Gateway) -> None:
    sub = str(uuid.uuid4())
    headers = {
        "Cookie": cookie(gw.key.token(sub=sub)),
        "Origin": ORIGIN,
        "Upgrade": "websocket",
        "Connection": "Upgrade",
    }
    h = gw.get("/atlas/v1/threads/t1/browser/view", headers=headers).json()["headers"]
    assert (h["upgrade"], h["connection"], h["x-uid"]) == ("websocket", "upgrade", sub)
    # 握手靠 Cookie：跨站页面发起的要挡住（浏览器会带 Origin）
    evil = {**headers, "Origin": "https://evil.test"}
    r = gw.get("/atlas/v1/threads/t1/browser/view", headers=evil)
    assert_error(r, 403, "CSRF_FAILED")
    # 没声明 WEBSOCKET 的路由不转成升级：Connection 被清掉，上游看到的是普通请求
    h = gw.get("/atlas/v1/threads/t1/other", headers=headers).json()["headers"]
    assert "connection" not in h


def test_body_limits_by_profile(gw: Gateway) -> None:
    auth = {"Authorization": f"Bearer {gw.key.token()}"}
    assert_error(
        gw.raw("POST", "/atlas/v1/threads", headers=auth, content_length=21 * 1024 * 1024),
        413,
        "PAYLOAD_TOO_LARGE",
    )
    size = 30 * 1024 * 1024
    r = gw.raw("POST", "/knowledge/v1/datasets/d1/documents", headers=auth, body=b"x" * size)
    assert r.status == 200 and r.json()["body_len"] == size


def test_passthrough_site(gw: Gateway) -> None:
    r = gw.get("/api/public/traces", host=LANGFUSE, headers={"X-Uid": "evil", "Cookie": "lf=1"})
    echo = r.json()
    assert echo["host"] == "langfuse.internal.techstz.com" and echo["uri"] == "/api/public/traces"
    assert "x-uid" not in echo["headers"] and echo["headers"]["cookie"] == "lf=1"
    assert r.header("strict-transport-security")


def test_unknown_sni_is_rejected(gw: Gateway) -> None:
    server = {d.name: d.args for d in gw.server(443, "evil.test")}
    assert server["ssl_reject_handshake"] == ["on"] and "ssl_certificate" not in server


def test_port_80(gw: Gateway) -> None:
    r = gw.get("/.well-known/acme-challenge/tok-123", port=80)
    assert (r.status, r.body) == (200, b"acme-proof")
    r = gw.get("/atlas-ui/x?y=1", port=80)
    assert (r.status, r.header("location")) == (301, f"https://{ATLAS}/atlas-ui/x?y=1")
    assert gw.get("/", host="evil.test", port=80).status == 444  # Nginx 的 444：直接关连接


def test_readyz(gw: Gateway) -> None:
    assert gw.admin("GET", "/healthz").body == b"ok\n"
    r = gw.admin("GET", "/readyz")
    assert r.status == 200 and r.json()["ready"] is True


def _metrics(gw: Gateway) -> dict[str, float]:
    r = gw.admin("GET", "/metrics")
    assert r.status == 200 and (r.header("content-type") or "").startswith("text/plain")
    samples = {}
    for family in parse_metrics(r.body.decode()):
        for s in family.samples:
            labels = ",".join(f"{k}={v}" for k, v in sorted(s.labels.items()))
            samples[f"{s.name}{{{labels}}}"] = s.value
    return samples


def test_metrics(gw: Gateway) -> None:
    """每条路由、每种结果一笔；没登记的地址、乱写的方法合成一类，不会越攒越多。"""
    before = _metrics(gw)
    assert gw.get("/atlas-ui/a").status == 200
    assert gw.get("/atlas/v1/threads").status == 401
    for path in ("/nope-1", "/nope-2/x"):
        assert gw.get(path).status == 404
    assert gw.raw("BREW", "/nope-3").status in (404, 405)
    gw.get("/atlas-ui/%00")
    events = gw.get("/atlas/v1/threads/t1/events", headers={"Cookie": cookie(gw.key.token())})
    assert events.status == 200
    after = _metrics(gw)

    def grew(sample: str) -> float:
        return after.get(sample, 0) - before.get(sample, 0)

    assert grew("http_requests_total{method=GET,route=atlas-ui:/,status=200}") == 1
    assert grew("http_requests_total{method=GET,route=atlas:/v1/,status=401}") == 1
    assert grew("http_requests_total{method=GET,route=-,status=404}") == 2
    assert grew("http_request_duration_seconds_count{method=GET,route=atlas-ui:/}") == 1
    assert grew("http_request_duration_seconds_bucket{le=+Inf,method=GET,route=atlas-ui:/}") == 1
    # 网关自己拒绝的不算转发
    assert grew("http_client_requests_total{outcome=ok,target=atlas-ui}") == 1
    assert grew("http_client_requests_total{outcome=client_error,target=atlas}") == 0
    # 事件流只数个数，不算耗时
    stream = "method=GET,route=atlas:/v1/threads/*/events"
    assert f"http_request_duration_seconds_count{{{stream}}}" not in after
    assert after["gateway_keys_ready{}"] == 1
    assert after["gateway_metrics_free_bytes{}"] > 0
    routes = {k.split("route=")[1].split(",")[0].rstrip("}") for k in after if "route=" in k}
    assert not [r for r in routes if "nope" in r]
    assert "BREW" not in str(after)


# ─────────────────────────────────────────────── 登录失败封禁


def test_login_failures_block_login_only(gw: Gateway) -> None:
    """同一 IP 上同一账号失败太多 → 只封这个账号的登录；同一 IP 失败太多 → 封这个 IP 的登录。
    已登录的请求、别的站点一律不拦（公司共用出口 IP，多人验证 2026-12-14 #5）。"""

    def login(account: str, password: str, path: str = "/uc/api/v1/auth/login") -> Resp:
        return gw.post(path, body=f'{{"account":"{account}","password":"{password}"}}'.encode())

    # 别的 401（没登录、令牌过期）不数
    for _ in range(5):
        assert gw.get("/atlas/v1/threads").status == 401
    assert login("zhang", "bad").status == 401
    assert login("zhang", "bad", "/uc/api/v1/auth/token").status == 401
    # 第 2 次（测试里账号阈值是 2）→ 这个 IP 上张三不能登录，密码对也不行；别人照常
    body = assert_error(login("zhang", "good"), 403, "LOGIN_BLOCKED")
    assert "2 分钟" in body["message"]
    assert login("Zhang ", "good").status == 403  # 账号不分大小写、去空白
    assert login("li", "good").status == 200
    # 登录成功不清零：IP 上第 3 次失败（IP 阈值是 3）→ 这个 IP 不能登录
    assert login("li", "bad").status == 401
    assert_error(login("wang", "good"), 403, "IP_BLOCKED")
    # 已登录的请求、页面、别的站点都不拦
    assert gw.get("/atlas-ui/").status == 200
    assert gw.get("/atlas/v1/threads").status == 401  # 照常走认证，不是 403
    assert gw.get("/", host=LANGFUSE).status == 200
    listed = gw.admin("GET", "/bans").json()
    assert listed["shared"] == "off"
    assert sorted(b.get("account", "") for b in listed["bans"]) == ["", "/zhang"]
    assert all(b["minutes_left"] == 2 and b["ip"] == CLIENT_IP for b in listed["bans"])
    assert gw.admin("DELETE", f"/bans/{CLIENT_IP}").json() == {"ip": CLIENT_IP, "was_banned": True}
    assert gw.admin("GET", "/bans").json()["bans"] == []
    assert login("zhang", "good").status == 200


def test_bans_and_counts_expire(gw: Gateway) -> None:
    def login(password: str) -> int:
        body = f'{{"account":"zhang","password":"{password}"}}'.encode()
        return gw.post("/uc/api/v1/auth/login", body=body).status

    assert login("bad") == 401
    gw.advance(61)  # 计数窗口 60 秒：上一次不算了
    assert login("bad") == 401 and login("good") == 200
    assert login("bad") == 401 and login("good") == 403
    gw.advance(121)  # 封 120 秒
    assert login("good") == 200


def test_allowed_networks_are_never_banned(tmp_path: Path) -> None:
    g = Gateway(tmp_path)
    g.prepare(GATEWAY_BAN_ALLOW="203.0.113.0/24")
    g.start()
    for _ in range(4):
        assert g.post("/uc/api/v1/auth/login", body=b'{"account":"z"}').status == 401
    assert g.admin("GET", "/bans").json()["bans"] == []
