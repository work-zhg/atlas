from __future__ import annotations

import ipaddress
import os
import re
from dataclasses import dataclass, field, fields
from enum import StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import yaml

FORBIDDEN_SEGMENTS = ("internal", "ops", "open", "keys/clients")


class Kind(StrEnum):
    API = "api"
    UI = "ui"


class AuthMode(StrEnum):
    AUTH = "auth"
    PASSTHROUGH = "passthrough"
    SELF_AUTH = "self_auth"
    PUBLIC = "public"


class ProxyProfile(StrEnum):
    DEFAULT = "DEFAULT"
    SSE = "SSE"
    WEBSOCKET = "WEBSOCKET"
    UPLOAD = "UPLOAD"
    LARGE_UPLOAD = "LARGE_UPLOAD"
    STREAM = "STREAM"


class SiteKind(StrEnum):
    ATLAS = "atlas"
    PASSTHROUGH = "passthrough"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Route:
    service: str
    kind: Kind
    subpath: str
    mode: AuthMode
    proxy: ProxyProfile
    pending_password_ok: bool = False
    login: bool = False
    preview: bool = False
    anonymous: bool = False
    legacy_paths: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return f"{self.service}:{self.subpath}"

    @property
    def is_glob(self) -> bool:
        return "*" in self.subpath

    @property
    def is_prefix(self) -> bool:
        return self.subpath.endswith("/")


@dataclass(frozen=True)
class Service:
    name: str
    kind: Kind
    routes: tuple[Route, ...]
    legacy_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Site:
    host: str
    kind: SiteKind
    name: str | None = None


@dataclass(frozen=True)
class Redirect:
    source: str
    target: str


@dataclass(frozen=True)
class JwtSettings:
    issuer: str = "atlas-usercenter"
    audience: str = "atlas-gateway"
    clock_skew: int = 30
    max_len: int = 8192
    access_cookie: str = "uc_access"
    csrf_cookie: str = "uc_csrf"
    csrf_header: str = "X-UC-CSRF"


@dataclass(frozen=True)
class JwksSettings:
    service: str = "uc"
    path: str = "/api/v1/auth/jwks"
    cache: str = "/var/lib/atlas-gateway/jwks.json"
    refresh: int = 300
    retry: int = 5
    kid_refetch_gap: int = 10
    timeout_ms: int = 3000


@dataclass(frozen=True)
class LocaleSettings:
    source: str = "zh-CN"
    fallback: str = "en-US"
    cookie: str = "uc_locale"
    path: str = "/api/v1/auth/locales"
    refresh: int = 60
    retry: int = 5


@dataclass(frozen=True)
class RedisTarget:
    host: str
    port: int
    password: str | None
    db: int


@dataclass(frozen=True)
class BanSettings:
    window: int = 600
    threshold: int = 100
    account_threshold: int = 10
    duration: int = 1800
    allow: tuple[str, ...] = ()
    redis: str = ""

    def redis_target(self) -> RedisTarget | None:
        if not self.redis:
            return None
        try:
            url = urlsplit(self.redis)
            if url.scheme != "redis" or url.username:
                raise ValueError
            return RedisTarget(
                host=str(ipaddress.IPv4Address(url.hostname or "")),
                port=url.port or 6379,
                password=unquote(url.password) if url.password else None,
                db=int(url.path.strip("/") or 0),
            )
        except ValueError:
            raise ConfigError(
                "gateway.ban.redis 要写成 redis://[:密码@]IPv4:端口[/库]（网关不解析域名）"
            ) from None


@dataclass(frozen=True)
class Settings:
    #: 内部 Ingress 的固定地址（IP:端口）——网关唯一的上游
    internal_ingress: str
    internal_suffix: str = "internal.techstz.com"
    root_ui: str = "atlas-ui"
    cert_dir: str = "/etc/letsencrypt/live"
    acme_root: str = "/var/www/acme"
    log_dir: str = "/var/log/atlas-gateway"
    admin_listen: str = "127.0.0.1:8081"
    https_port: int = 443
    http_port: int = 80
    jwt: JwtSettings = field(default_factory=JwtSettings)
    jwks: JwksSettings = field(default_factory=JwksSettings)
    locales: LocaleSettings = field(default_factory=LocaleSettings)
    ban: BanSettings = field(default_factory=BanSettings)

    @property
    def ingress_host(self) -> str:
        return self.internal_ingress.rsplit(":", 1)[0]

    @property
    def ingress_port(self) -> int:
        return int(self.internal_ingress.rsplit(":", 1)[1])

    def internal_host(self, name: str) -> str:
        return f"{name}.{self.internal_suffix}"


@dataclass(frozen=True)
class RouteTable:
    settings: Settings
    sites: tuple[Site, ...]
    services: tuple[Service, ...]
    redirects: tuple[Redirect, ...] = ()

    @classmethod
    def load(cls, path: str | Path, env: dict[str, str] | None = None) -> RouteTable:
        env = dict(os.environ) if env is None else env
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ConfigError("routes.yaml 顶层应该是映射")
        missing: set[str] = set()
        raw = _substitute(raw, env, missing)
        if missing:
            raise ConfigError(f"缺环境变量：{', '.join(sorted(missing))}")

        gw = raw.get("gateway") or {}
        scalar = {
            "internal_ingress",
            "internal_suffix",
            "root_ui",
            "cert_dir",
            "acme_root",
            "log_dir",
            "admin_listen",
            "https_port",
            "http_port",
        }
        extra = set(gw) - scalar - {"jwt", "jwks", "ban"}
        if extra:
            raise ConfigError(f"gateway 有不认识的字段：{sorted(extra)}")
        plain = {k: gw[k] for k in scalar if gw.get(k) not in (None, "")}
        if "internal_ingress" not in plain:
            raise ConfigError("gateway.internal_ingress 必填（内部 Ingress 的 IP:端口）")
        for port in ("https_port", "http_port"):
            if port in plain:
                plain[port] = int(plain[port])
        settings = Settings(
            **plain,
            jwt=_section(gw, "jwt", JwtSettings),
            jwks=_section(gw, "jwks", JwksSettings),
            ban=_section(gw, "ban", BanSettings),
        )

        sites = []
        for s in raw.get("sites") or []:
            if not s.get("host"):
                continue
            try:
                sites.append(
                    Site(host=str(s["host"]).lower(), kind=SiteKind(s["kind"]), name=s.get("name"))
                )
            except (KeyError, ValueError) as exc:
                raise ConfigError(f"站点写错了：{s}") from exc
        services = tuple(_service(s) for s in raw.get("services") or [])
        redirects = tuple(
            Redirect(source=str(r["from"]), target=str(r["to"])) for r in raw.get("redirects") or []
        )
        return cls(settings=settings, sites=tuple(sites), services=services, redirects=redirects)

    def routes(self) -> list[Route]:
        return [r for s in self.services for r in s.routes]

    def service(self, name: str) -> Service | None:
        return next((s for s in self.services if s.name == name), None)


_VAR = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)(?::-([^}]*))?\}")


def _substitute(value: Any, env: dict[str, str], missing: set[str]) -> Any:
    if isinstance(value, str):

        def repl(m: re.Match[str]) -> str:
            name, default = m.group(1), m.group(2)
            if name in env:
                return env[name]
            if default is not None:
                return default
            missing.add(name)
            return ""

        return _VAR.sub(repl, value)
    if isinstance(value, list):
        return [_substitute(v, env, missing) for v in value]
    if isinstance(value, dict):
        return {k: _substitute(v, env, missing) for k, v in value.items()}
    return value


def _section(raw: dict[str, Any], key: str, cls: Any) -> Any:
    data = raw.get(key) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"gateway.{key} 应该是映射")
    known = {f.name for f in fields(cls)}
    extra = set(data) - known
    if extra:
        raise ConfigError(f"gateway.{key} 有不认识的字段：{sorted(extra)}")
    if key == "ban" and "allow" in data:
        data = {**data, "allow": tuple(_split_list(data["allow"]))}
    defaults = cls()
    out: dict[str, Any] = {}
    for k, v in data.items():
        if isinstance(getattr(defaults, k), int) and isinstance(v, str):
            try:
                v = int(v)
            except ValueError as exc:
                raise ConfigError(f"gateway.{key}.{k} 要是整数：{v!r}") from exc
        out[k] = v
    return cls(**out)


def _split_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return [str(v).strip() for v in value if str(v).strip()]


def _route(service: str, kind: Kind, raw: dict[str, Any]) -> Route:
    allowed = {
        "subpath",
        "mode",
        "proxy",
        "pending_password_ok",
        "login",
        "preview",
        "anonymous",
        "legacy_paths",
    }
    extra = set(raw) - allowed
    if extra:
        raise ConfigError(f"服务 {service} 的路由有不认识的字段：{sorted(extra)}")
    default_mode = AuthMode.AUTH if kind is Kind.API else AuthMode.PUBLIC
    try:
        return Route(
            service=service,
            kind=kind,
            subpath=str(raw.get("subpath", "/")),
            mode=AuthMode(raw.get("mode", default_mode)),
            proxy=ProxyProfile(raw.get("proxy", ProxyProfile.DEFAULT)),
            pending_password_ok=bool(raw.get("pending_password_ok", False)),
            login=bool(raw.get("login", False)),
            preview=bool(raw.get("preview", False)),
            anonymous=bool(raw.get("anonymous", False)),
            legacy_paths=tuple(raw.get("legacy_paths") or ()),
        )
    except ValueError as exc:
        raise ConfigError(f"服务 {service}：{exc}") from exc


def _service(raw: dict[str, Any]) -> Service:
    allowed = {"name", "kind", "routes", "legacy_names", "mode", "proxy"}
    extra = set(raw) - allowed
    if extra:
        raise ConfigError(f"服务 {raw.get('name')} 有不认识的字段：{sorted(extra)}")
    name = str(raw["name"])
    try:
        kind = Kind(raw["kind"])
    except (KeyError, ValueError) as exc:
        raise ConfigError(f"服务 {name} 的 kind 只能是 api 或 ui") from exc
    base: dict[str, Any] = {k: raw[k] for k in ("mode", "proxy") if k in raw}
    routes_raw = raw.get("routes") or [{}]
    routes = tuple(_route(name, kind, {**base, **r}) for r in routes_raw)
    return Service(
        name=name, kind=kind, routes=routes, legacy_names=tuple(raw.get("legacy_names") or ())
    )
