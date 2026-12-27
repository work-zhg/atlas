from __future__ import annotations

import sys
from functools import cache
from pathlib import Path

import pytest
import yaml
from atlas_gateway.model import ConfigError, RouteTable
from atlas_gateway.paths import glob_regex, plan
from atlas_gateway.render import ConfigRenderer
from atlas_gateway.rules import SafetyRules

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))

from release import Deployment  # noqa: E402

ROUTES = Path(__file__).resolve().parents[1] / "routes.yaml"
ENV = {"ATLAS_PUBLIC_HOST": "atlas.example.com", "GATEWAY_INTERNAL_INGRESS": "10.96.0.20:80"}


def table_from(tmp_path: Path, text: str, env: dict[str, str] | None = None):
    p = tmp_path / "routes.yaml"
    p.write_text(text, encoding="utf-8")
    return RouteTable.load(p, {**ENV, **(env or {})})


BASE = """
gateway:
  internal_ingress: "${GATEWAY_INTERNAL_INGRESS}"
sites:
  - {host: "${ATLAS_PUBLIC_HOST}", kind: atlas}
services:
  - {name: uc, kind: api}
  - {name: atlas-ui, kind: ui}
"""


def problems(tmp_path: Path, services: str, extra: str = "") -> list[str]:
    table = table_from(tmp_path, BASE + services + extra)
    return [str(p) for p in SafetyRules(table).check()]


def test_real_routes_pass() -> None:
    table = RouteTable.load(ROUTES, ENV)
    assert SafetyRules(table).check() == []


def test_missing_env_is_listed(tmp_path: Path) -> None:
    p = tmp_path / "routes.yaml"
    p.write_text(BASE, encoding="utf-8")
    with pytest.raises(ConfigError, match="ATLAS_PUBLIC_HOST, GATEWAY_INTERNAL_INGRESS"):
        RouteTable.load(p, {})


def test_optional_site_skipped_when_host_empty() -> None:
    table = RouteTable.load(ROUTES, ENV)
    assert [s.host for s in table.sites] == ["atlas.example.com"]
    table = RouteTable.load(ROUTES, {**ENV, "ATLAS_LANGFUSE_HOST": "langfuse.example.com"})
    assert [s.host for s in table.sites] == ["atlas.example.com", "langfuse.example.com"]


def test_env_numbers_become_ints() -> None:
    table = RouteTable.load(
        ROUTES,
        {**ENV, "GATEWAY_BAN_THRESHOLD": "3", "GATEWAY_BAN_ALLOW": "10.0.0.0/8, 192.168.1.7"},
    )
    assert table.settings.ban.threshold == 3
    assert table.settings.ban.account_threshold == 10
    assert table.settings.ban.allow == ("10.0.0.0/8", "192.168.1.7")


def test_shared_ban_redis() -> None:
    assert "redis" not in ConfigRenderer(RouteTable.load(ROUTES, ENV)).lua_settings()["ban"]
    table = RouteTable.load(
        ROUTES, {**ENV, "GATEWAY_BAN_REDIS": "redis://:p%40ss@10.43.0.9:6380/2"}
    )
    assert SafetyRules(table).check() == []
    assert ConfigRenderer(table).lua_settings()["ban"]["redis"] == {
        "host": "10.43.0.9",
        "port": 6380,
        "password": "p@ss",
        "db": 2,
    }
    for bad in ("redis://:s3cret@redis.svc:6379", "10.43.0.9:6379", "redis://:s3cret@10.43.0.9/x"):
        [problem] = SafetyRules(RouteTable.load(ROUTES, {**ENV, "GATEWAY_BAN_REDIS": bad})).check()
        assert problem.where == "gateway.ban.redis" and "s3cret" not in str(problem)


@pytest.mark.parametrize(
    ("services", "needle"),
    [
        ("  - {name: ops, kind: api}\n", "是禁区段"),
        ("  - {name: Bad_Name, kind: api}\n", "不是合法的域名标签"),
        ("  - {name: foo-ui, kind: api}\n", "种类和名字不一致"),
        ("  - {name: foo, kind: ui}\n", "种类和名字不一致"),
        ("  - name: foo\n    kind: api\n    routes: [{subpath: /v1/ops/}]\n", "含禁区段"),
        ("  - name: foo\n    kind: api\n    routes: [{subpath: /v1/../x}]\n", "不合法的段"),
        ("  - name: foo\n    kind: api\n    routes: [{subpath: /v1/a*/b}]\n", "不合法的段"),
        ("  - {name: foo, kind: api, proxy: WEBSOCKET}\n", "WEBSOCKET 只给显式声明的子路径"),
        ("  - {name: foo, kind: api, mode: public}\n", "public 只能用在预览站点"),
        (
            "  - name: foo\n    kind: api\n"
            "    routes: [{subpath: /, mode: public, anonymous: true}]\n",
            "不能整个服务都不验登录",
        ),
        (
            "  - name: foo\n    kind: api\n    routes: [{subpath: /signup/, anonymous: true}]\n",
            "anonymous 只给后端的 public 路由",
        ),
        (
            "  - name: foo\n    kind: api\n    routes: [{subpath: /login, login: true}]\n",
            "只能是 passthrough",
        ),
        (
            "  - name: foo\n    kind: api\n"
            "    routes: [{subpath: /x/, mode: self_auth, pending_password_ok: true}]\n",
            "只对 auth",
        ),
        ("  - {name: foo-ui, kind: ui, mode: auth}\n", "前端只能是 public"),
        (
            "  - name: foo\n    kind: api\n    routes: [{subpath: /a/}, {subpath: /a/}]\n",
            "登记了 2 次",
        ),
        ("  - {name: foo, kind: api, legacy_names: [uc]}\n", "用了 2 次"),
    ],
)
def test_rule_violations(tmp_path: Path, services: str, needle: str) -> None:
    found = problems(tmp_path, services)
    assert any(needle in p for p in found), found


def test_takeover_open_at_path_end_is_allowed(tmp_path: Path) -> None:
    found = problems(
        tmp_path,
        "  - name: foo\n    kind: api\n    routes: [{subpath: /v1/runs/*/takeovers/*/open}]\n",
    )
    assert found == []


def test_redirect_collides_with_whole_service(tmp_path: Path) -> None:
    found = problems(tmp_path, "", "redirects:\n  - {from: /uc, to: /atlas-ui}\n")
    assert any("location /uc/ 生成了 2 次" in p for p in found), found


@pytest.mark.parametrize("name", ["uc", "nope-ui"])
def test_website_goes_through_a_registered_frontend(tmp_path: Path, name: str) -> None:
    text = BASE.replace("gateway:\n", f"gateway:\n  root_ui: {name}\n")
    [problem] = SafetyRules(table_from(tmp_path, text)).check()
    assert problem.where == "gateway.root_ui"


def test_internal_ingress_must_be_ip(tmp_path: Path) -> None:
    table = table_from(tmp_path, BASE, {"GATEWAY_INTERNAL_INGRESS": "ingress.local:80"})
    assert any("IPv4:端口" in str(p) for p in SafetyRules(table).check())


def test_missing_cert_is_marked(tmp_path: Path) -> None:
    table = RouteTable.load(ROUTES, ENV)
    found = SafetyRules(table, cert_root=tmp_path).check()
    assert {p.missing_cert_host for p in found} == {"atlas.example.com"}


def test_glob_regex() -> None:
    assert glob_regex("/atlas/v1/threads/*/events") == "^/atlas/v1/threads/[^/]+/events$"
    assert glob_regex("/atlas/v1/x/*/") == "^/atlas/v1/x/[^/]+/"


def test_plan_strips_name_for_api_and_keeps_ui() -> None:
    locs = {loc.match: loc for loc in plan(RouteTable.load(ROUTES, ENV))}
    atlas = locs["/atlas/v1/"]
    assert (atlas.upstream_uri, atlas.host) == ("/v1/", "atlas.internal.techstz.com")
    legacy = locs["/atlas-api/v1/"]
    assert legacy.upstream_uri == "/v1/"
    ui = locs["/atlas-ui/"]
    assert ui.upstream_uri is None and ui.host == "atlas-ui.internal.techstz.com"
    root = locs["= /atlas-ui"]
    assert root.upstream_uri is None and root.route is ui.route
    exact = locs["= /device/connect"]
    assert exact.upstream_uri == "/connect"
    events = locs["~ ^/atlas/v1/threads/[^/]+/events$"]
    assert events.rewrite == "^/atlas(/.*)$ $1 break"
    preview = locs["/v1/previews/"]
    assert preview.upstream_uri == "/v1/previews/" and preview.route.preview


def test_plan_regex_before_nothing_and_sorted_by_specificity() -> None:
    locs = plan(RouteTable.load(ROUTES, ENV))
    regex = [loc for loc in locs if loc.is_regex]
    assert [loc.literal_len for loc in regex] == sorted(
        (loc.literal_len for loc in regex), reverse=True
    )


def test_render_writes_everything(tmp_path: Path) -> None:
    table = RouteTable.load(ROUTES, {**ENV, "GATEWAY_BAN_ALLOW": "10.0.0.0/8"})
    files = ConfigRenderer(table).render(tmp_path / "out", install_dir="/etc/openresty/atlas")
    names = {p.relative_to(tmp_path / "out").as_posix() for p in files}
    assert {"nginx.conf", "sites.conf", "atlas-routes.conf", "errors.conf", "gateway.json"} <= names
    assert "lua/atlas_gw/jwt.lua" in names and "proxy/identity.conf" in names
    nginx = (tmp_path / "out" / "nginx.conf").read_text()
    assert (
        "more_clear_input_headers X-Uid X-Tenant-Id X-Auth-Uid X-Caller-App X-Ops-Timestamp"
        in nginx
    )
    assert "X-Ops-*" not in nginx
    routes = (tmp_path / "out" / "atlas-routes.conf").read_text()
    login = routes.split("location = /uc/api/v1/auth/login {", 1)[1].split("\n}\n", 1)[0]
    assert 'atlas_gw.ban").check()' in login and 'atlas_gw.ban").record()' in login
    assert 'atlas_gw.ban").check()' not in nginx
    assert routes.count('atlas_gw.ban").check()') == 2
    assert (
        "gw_json_nopath"
        in routes.split("location /atlas/v1/previews/ {", 1)[1].split("\n}\n", 1)[0]
    )
    errors = (tmp_path / "out" / "errors.conf").read_text()
    assert '"request_id":"$request_id"' in errors


def test_signup_is_anonymous_rest_of_opscenter_needs_login(tmp_path: Path) -> None:
    ConfigRenderer(RouteTable.load(ROUTES, ENV)).render(
        tmp_path / "out", install_dir="/etc/openresty/atlas"
    )
    routes = (tmp_path / "out" / "atlas-routes.conf").read_text()

    def block(head: str) -> str:
        return routes.split(head, 1)[1].split("\n}\n", 1)[0]

    assert "atlas_gw.access" not in block("location = /opscenter/api/v1/signup {")
    assert "atlas_gw.access" not in block("location /opscenter/api/v1/signup/ {")
    assert "proxy/identity.conf" not in block("location /opscenter/api/v1/signup/ {")
    assert "atlas_gw.access" in block("location /opscenter/ {")


def test_saving_my_profile_is_not_redirected(tmp_path: Path) -> None:
    ConfigRenderer(RouteTable.load(ROUTES, ENV)).render(
        tmp_path / "out", install_dir="/etc/openresty/atlas"
    )
    routes = (tmp_path / "out" / "atlas-routes.conf").read_text()
    head = "location = /uc/api/v1/me {"
    assert "atlas_gw.access" in routes.split(head, 1)[1].split("\n}\n", 1)[0]


def test_lua_settings_only_auth_routes() -> None:
    import json

    from atlas_gateway.render import ConfigRenderer

    s = ConfigRenderer(RouteTable.load(ROUTES, ENV)).lua_settings()
    assert s["routes"]["uc:/api/v1/me/"] == {"pending_password_ok": True}
    assert "uc:/api/v1/auth/login" not in s["routes"]
    assert s["jwks"] == {
        "addr": "10.96.0.20",
        "port": 80,
        "host": "uc.internal.techstz.com",
        "path": "/api/v1/auth/jwks",
        "cache": "/var/lib/atlas-gateway/jwks.json",
        "refresh": 300,
        "retry": 5,
        "kid_refetch_gap": 10,
        "timeout_ms": 3000,
    }
    json.dumps(s)


@cache
def _ingress_paths() -> dict[str, list[tuple[str, str]]]:
    samples = {"__HOST_IP__": "10.0.0.9", "__PUBLIC_ORIGIN__": "https://x"}
    samples |= {"__PUBLIC_HTTPS__": "true", "__PLATFORM_NETWORKS__": "[]"}
    deployment = Deployment(samples)
    docs = [
        d for s in deployment.services.values() for d in deployment.render(s, deployment.values(s))
    ]
    for f in (ROOT / "deploy/server").glob("*.yaml"):
        docs += [d for d in yaml.safe_load_all(f.read_text(encoding="utf-8")) if d]
    out: dict[str, list[tuple[str, str]]] = {}
    for doc in docs:
        if doc.get("kind") == "Ingress":
            for r in doc["spec"]["rules"]:
                paths = [(p["path"], p["pathType"]) for p in r["http"]["paths"]]
                out.setdefault(r["host"], []).extend(paths)
    return out


def test_every_service_has_internal_ingress() -> None:
    env = {"ATLAS_LANGFUSE_HOST": "langfuse.example.com", "ATLAS_GITEA_HOST": "gitea.example.com"}
    table = RouteTable.load(ROUTES, {**ENV, **env})
    names = [svc.name for svc in table.services] + ["langfuse", "gitea"]
    assert set(_ingress_paths()) == {table.settings.internal_host(name) for name in names}


def test_every_api_route_is_let_through_by_its_ingress() -> None:
    def covered(subpath: str, paths: list[tuple[str, str]]) -> bool:
        want = subpath.split("*")[0]
        return any(
            want == path if kind == "Exact" else (want + "/").startswith(path.rstrip("/") + "/")
            for path, kind in paths
        )

    table = RouteTable.load(ROUTES, ENV)
    ingress = _ingress_paths()
    missing = [
        f"{svc.name} {route.subpath}"
        for svc in table.services
        if svc.kind == "api"
        for route in svc.routes
        if not covered(route.subpath, ingress[table.settings.internal_host(svc.name)])
    ]
    assert missing == []
