"""进程里的网关：渲染好的真配置 + 真的 Lua 模块，按 Nginx 的规则走完一个请求。

不起 OpenResty、不开端口：配置由 nginx_conf 读，Lua 由 fake_ngx 跑，上游（内部 Ingress 后面的
各个服务）是 Services，收到什么就回显什么。TLS 握手、缓冲、WebSocket 转发是 Nginx 自己的行为，
这里只能核对指令。
"""

from __future__ import annotations

import base64
import json
import time
import uuid
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path
from typing import Any

import nginx_conf as conf
from atlas_gateway.model import RouteTable
from atlas_gateway.render import ConfigRenderer
from atlas_gateway.rules import SafetyRules
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fake_ngx import Clock, LuaWorker, RedisHosts, SharedDict

ROUTES = Path(__file__).resolve().parents[1] / "routes.yaml"
ATLAS = "atlas.test"
LANGFUSE = "langfuse.test"
ISSUER, AUDIENCE = "atlas-usercenter", "atlas-gateway"
CLIENT_IP = "203.0.113.9"


# ─────────────────────────────────────────────── 令牌


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


@dataclass
class SigningKey:
    kid: str
    key: Ed25519PrivateKey = field(default_factory=Ed25519PrivateKey.generate)

    def jwk(self) -> dict:
        raw = self.key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        return {
            "kty": "OKP",
            "crv": "Ed25519",
            "kid": self.kid,
            "x": b64url(raw),
            "use": "sig",
            "alg": "EdDSA",
        }

    def token(self, *, header: dict | None = None, **claims) -> str:
        now = int(time.time())
        body = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": str(uuid.uuid4()),
            "tid": str(uuid.uuid4()),
            "mcp": False,
            "iat": now,
            "exp": now + 900,
            **claims,
        }
        h = {"alg": "EdDSA", "typ": "JWT", "kid": self.kid, **(header or {})}
        signing_input = f"{b64url(json.dumps(h).encode())}.{b64url(json.dumps(body).encode())}"
        return f"{signing_input}.{b64url(self.key.sign(signing_input.encode()))}"


def jwks(*keys: SigningKey) -> str:
    return json.dumps({"keys": [k.jwk() for k in keys]})


# ─────────────────────────────────────────────── 上游


@dataclass
class Resp:
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    def header(self, name: str) -> str | None:
        return self.headers.get(name.lower())

    def json(self) -> Any:
        return json.loads(self.body)


def _json(status: int, value: object, **headers: str) -> Resp:
    return Resp(status, headers, json.dumps(value).encode())


class Services:
    """内部 Ingress 后面的各个服务：发公钥、登录，其余一律回显收到的请求。"""

    def __init__(self) -> None:
        self.jwks: str | None = None  # None = 用户中心还没发布公钥
        self.fetches = 0

    def handle(
        self, host: str, method: str, uri: str, headers: dict[str, str], body: bytes
    ) -> Resp:
        path = uri.partition("?")[0]
        name = host.partition(".")[0]
        if name == "uc" and path == "/api/v1/auth/jwks":
            self.fetches += 1
            if self.jwks is None:
                return _json(404, {"detail": "还没有公钥"})
            return Resp(200, {}, self.jwks.encode())
        if name == "uc" and path in ("/api/v1/auth/login", "/api/v1/auth/token"):
            if b"good" in body:
                return _json(200, {"ok": True}, **{"set-cookie": "uc_access=tok; Path=/; HttpOnly"})
            return _json(401, {"code": "INVALID_CREDENTIALS"})
        stream = {"content-type": "text/event-stream"} if path.endswith("/events") else {}
        return _json(
            200,
            {"method": method, "uri": uri, "host": host, "headers": headers, "body_len": len(body)},
            **stream,
        )

    def wire(self, request: bytes) -> bytes:
        """公钥环自己拼的 HTTP/1.0 请求；空的 = 只是连上来。"""
        if not request:
            return b""
        head, _, body = request.partition(b"\r\n\r\n")
        line, *rest = head.decode().split("\r\n")
        method, uri, _ = line.split(" ")
        headers = {k.lower(): v for k, _, v in (h.partition(": ") for h in rest)}
        r = self.handle(headers["host"], method, uri, headers, body)
        return (
            f"HTTP/1.1 {r.status} {HTTPStatus(r.status).phrase}\r\n"
            f"Content-Length: {len(r.body)}\r\n\r\n"
        ).encode() + r.body


# ─────────────────────────────────────────────── 网关


#: 不影响「这个请求怎么走」的指令；要核对的用例自己从 location() 里取
_NO_EFFECT = {
    "access_log", "add_header", "client_max_body_size", "default_type", "error_page",
    "http2", "listen", "location", "log_by_lua_block", "proxy_buffering", "proxy_cache",
    "proxy_connect_timeout", "proxy_http_version", "proxy_read_timeout",
    "proxy_request_buffering", "proxy_send_timeout", "proxy_set_header", "root", "server_name",
    "ssl_certificate", "ssl_certificate_key", "ssl_reject_handshake", "try_files",
}  # fmt: skip


class Gateway:
    """一台网关。start 之后可以发请求；reload、restart 换一个 worker。"""

    def __init__(self, root: Path, redis_hosts: RedisHosts | None = None) -> None:
        self.root = root
        self.cache = root / "cache" / "jwks.json"
        self.clock = Clock()
        self.services = Services()
        self.redis_hosts = redis_hosts or RedisHosts()
        self.key = SigningKey("k-1")

    # ── 生命周期

    def prepare(self, **env: str) -> None:
        certs, acme, out = self.root / "certs", self.root / "acme", self.root / "out"
        for d in (acme / ".well-known" / "acme-challenge", self.cache.parent):
            d.mkdir(parents=True)
        for host in (ATLAS, LANGFUSE):
            (certs / host).mkdir(parents=True)
            for name in ("fullchain.pem", "privkey.pem"):
                (certs / host / name).touch()
        (acme / ".well-known" / "acme-challenge" / "tok-123").write_text("acme-proof")
        table = RouteTable.load(
            ROUTES,
            {
                "ATLAS_PUBLIC_HOST": ATLAS,
                "ATLAS_LANGFUSE_HOST": LANGFUSE,
                "GATEWAY_INTERNAL_INGRESS": "127.0.0.1:18080",
                "GATEWAY_CERT_DIR": str(certs),
                "GATEWAY_ACME_ROOT": str(acme),
                "GATEWAY_JWKS_CACHE": str(self.cache),
                "GATEWAY_JWKS_RETRY": "1",
                "GATEWAY_JWKS_REFRESH": "300",
                "GATEWAY_BAN_THRESHOLD": "3",
                "GATEWAY_BAN_ACCOUNT_THRESHOLD": "2",
                "GATEWAY_BAN_WINDOW": "60",
                "GATEWAY_BAN_DURATION": "120",
                **env,
            },
        )
        problems = SafetyRules(table, cert_root=certs).check()
        assert not problems, problems
        ConfigRenderer(table).render(out, install_dir=str(out))
        self.http = conf.first(conf.load(out / "nginx.conf"), "http").block

    def start(self) -> None:
        self._shared = {
            d.args[0]: SharedDict(self.clock) for d in conf.every(self.http, "lua_shared_dict")
        }
        self.reload()

    def reload(self) -> None:
        """换 worker：模块重新载入，共享内存还在。"""
        self.lua = LuaWorker(
            package_path=conf.first(self.http, "lua_package_path").args[0],
            shared=self._shared,
            clock=self.clock,
            upstream=self.services.wire,
            redis_hosts=self.redis_hosts,
        )
        self.lua.run(conf.first(self.http, "init_by_lua_block").lua)
        self.lua.run(conf.first(self.http, "init_worker_by_lua_block").lua)
        self.lua.run_due_timers()

    def advance(self, seconds: float) -> None:
        self.clock.advance(seconds)
        self.lua.run_due_timers()

    def publish(self, *keys: SigningKey) -> None:
        self.services.jwks = jwks(*keys)

    # ── 请求

    def server(self, port: int, host: str) -> list[conf.Directive]:
        """接这个端口、这个域名（SNI）的 server；没有就是 default_server。"""
        default = None
        for s in conf.every(self.http, "server"):
            listen = conf.first(s.block, "listen").args
            if listen[0].rpartition(":")[2] != str(port):
                continue
            if any(host in n.args for n in conf.every(s.block, "server_name")):
                return s.block
            if "default_server" in listen or port == 8081:
                default = s.block
        assert default is not None, f"没有 server 听 {port}"
        return default

    def location(self, path: str, *, host: str = ATLAS) -> dict[str, list[str]]:
        """这个地址落在哪个 location，它最终生效的指令（同名的取最里层、最后一条）。"""
        server = self.server(443, host)
        loc, _ = conf.pick_location(server, conf.normalize(path))
        return {d.name: d.args for d in [*self.http, *server, *loc.block]}

    def raw(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        host: str = ATLAS,
        port: int = 443,
        content_length: int | None = None,
    ) -> Resp:
        sent = {k.lower(): v for k, v in {"Host": host, **(headers or {})}.items()}
        length = len(body) if content_length is None else content_length
        if length:
            sent["content-length"] = str(length)
        for name in conf.first(self.http, "more_clear_input_headers").args:
            sent.pop(name.lower(), None)
        raw_path, _, args = path.partition("?")
        v = {
            "request_id": uuid.uuid4().hex,
            "remote_addr": CLIENT_IP,
            "scheme": "https" if port == 443 else "http",
            "host": host,
            "request_uri": path,
            "uri": conf.normalize(raw_path),
            "args": args,
            "request_time": "0.002",
            **{f"http_{k.replace('-', '_')}": val for k, val in sent.items()},
        }
        for pair in sent.get("cookie", "").split("; "):
            name, eq, value = pair.partition("=")
            if eq:
                v[f"cookie_{name}"] = value
        for m in conf.every(self.http, "map"):
            v[m.args[1].removeprefix("$")] = conf.map_value(m, v)
        request = _Request(self, self.server(port, host), v, method, sent, body, length)
        response = request.run()
        for d in conf.every(request.server, "add_header"):
            response.headers[d.args[0].lower()] = d.args[1]
        self.lua.run_due_timers()  # 响应发完之后，log 阶段起的定时器
        return response

    def get(self, path: str, **kw: Any) -> Resp:
        return self.raw("GET", path, **kw)

    def post(self, path: str, body: bytes = b"{}", **kw: Any) -> Resp:
        return self.raw("POST", path, body=body, **kw)

    def admin(self, method: str, path: str) -> Resp:
        return self.raw(method, path, host="localhost", port=8081)


@dataclass
class _Request:
    gateway: Gateway
    server: list[conf.Directive]
    vars: dict[str, str]
    method: str
    headers: dict[str, str]
    body: bytes
    length: int
    rewritten: bool = False

    def run(self) -> Resp:
        lua = self.gateway.lua
        lua.begin(self.vars, self.method, self.body)
        block = self.server
        done = self._rewrite_phase(block)
        if not done:
            loc, groups = conf.pick_location(block, self.vars["uri"])
            self.vars.update(groups)
            block = loc.block
            done = self._rewrite_phase(block) or self._too_large(loc) or self._content(loc)
        self.vars["status"] = str(done.status)
        # 里层写了 log_by_lua 就不用外层的：location → server → http
        for level in (block, self.server, self.gateway.http):
            if logs := conf.every(level, "log_by_lua_block"):
                lua.log_phase(logs[0].lua, done.status, done.headers)
                break
        return done

    def _rewrite_phase(self, items: list[conf.Directive]) -> Resp | None:
        for d in items:
            if d.name == "set":
                self.vars[d.args[0].removeprefix("$")] = conf.expand(d.args[1], self.vars)
            elif d.name == "return":
                return self._return(d)
            elif d.name == "if":
                value = conf.expand(d.args[0].strip("()"), self.vars)
                if value not in ("", "0"):
                    return self._rewrite_phase(d.block)
            elif d.name == "rewrite":
                done = self._rewrite(*d.args)
                if done:
                    return done
            elif d.name not in _NO_EFFECT and not d.name.endswith("_by_lua_block"):
                assert d.name == "proxy_pass", f"用具不认识这条指令：{d.name}"
        return None

    def _return(self, d: conf.Directive) -> Resp:
        status = int(d.args[0])
        text = conf.expand(d.args[1], self.vars) if len(d.args) > 1 else ""
        if status in (301, 302):
            return Resp(status, {"location": text})
        return Resp(status, {}, text.encode())

    def _rewrite(self, pattern: str, target: str, flag: str) -> Resp | None:
        m = conf.re.match(pattern, self.vars["uri"])
        if not m:
            return None
        uri = conf.re.sub(r"\$(\d)", lambda g: m.group(int(g.group(1))), target)
        if flag == "permanent":
            return Resp(301, {"location": conf.escape(uri) + self._query()})
        assert flag == "break", flag
        self.vars["uri"], self.rewritten = uri, True
        return None

    def _query(self) -> str:
        return f"?{self.vars['args']}" if self.vars["args"] else ""

    def _too_large(self, loc: conf.Directive) -> Resp | None:
        limits = conf.every(loc.block, "client_max_body_size")
        if not limits or self.length <= conf.size(limits[-1].args[0]):
            return None
        page = next(d for d in conf.every(self.server, "error_page") if d.args[0] == "413")
        named = next(d for d in conf.every(self.server, "location") if d.args == [page.args[1]])
        return self._rewrite_phase(named.block)

    def _content(self, loc: conf.Directive) -> Resp:
        for d in loc.block:
            if d.name in ("access_by_lua_block", "content_by_lua_block"):
                ended = self.gateway.lua.phase(d.lua)
                if ended:
                    return Resp(*ended)
        if proxy := conf.every(loc.block, "proxy_pass"):
            return self._proxy(loc, proxy[0].args[0])
        file = Path(conf.first(loc.block, "root").args[0] + self.vars["uri"])
        return Resp(200, {}, file.read_bytes()) if file.is_file() else Resp(404)

    def _proxy(self, loc: conf.Directive, target: str) -> Resp:
        rest = target.removeprefix("http://internal_ingress")
        assert rest != target, target
        if self.rewritten:
            uri = conf.escape(self.vars["uri"]) + self._query()
        elif rest:
            uri = conf.escape(rest + self.vars["uri"].removeprefix(loc.args[-1])) + self._query()
        else:
            uri = self.vars["request_uri"]
        headers = {**self.headers, "connection": "close"}
        for d in conf.every(loc.block, "proxy_set_header"):
            name, value = d.args[0].lower(), conf.expand(d.args[1], self.vars)
            headers.pop(name, None)
            if value:  # 空值 = 不转发这个头
                headers[name] = value
        done = self.gateway.services.handle(headers["host"], self.method, uri, headers, self.body)
        self.vars |= {
            "upstream_addr": "127.0.0.1:18080",
            "upstream_status": str(done.status),
            "upstream_header_time": "0.001",
        }
        return done
