from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .model import FORBIDDEN_SEGMENTS, AuthMode, RouteTable
from .paths import plan

SCRUB_HEADERS = (
    "X-Uid",
    "X-Tenant-Id",
    "X-Auth-Uid",
    "X-Caller-App",
    "X-Ops-Timestamp",
    "X-Ops-Signature",
    "X-Ops-Operator",
    "X-Ops-Operator-Name",
    "X-Ops-Operation",
)

_ERRORS = (
    (413, "PAYLOAD_TOO_LARGE", "request.tooLarge"),
    (500, "GATEWAY_ERROR", "request.systemBusy"),
    (502, "UPSTREAM_UNAVAILABLE", "request.systemBusy"),
    (503, "UPSTREAM_UNAVAILABLE", "request.systemBusy"),
    (504, "UPSTREAM_TIMEOUT", "request.systemBusy"),
)


def _translations() -> dict[str, dict[str, str]]:
    locales = resources.files("atlas_gateway") / "locales"
    return {
        f.name.removesuffix(".json"): json.loads(f.read_text(encoding="utf-8"))
        for f in sorted(locales.iterdir(), key=lambda p: p.name)
        if f.name.endswith(".json")
    }


def error_body(code: str, message: str, request_id: str = "$request_id") -> str:
    return json.dumps(
        {
            "code": code,
            "message": message,
            "details": {},
            "request_id": request_id,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


@dataclass(frozen=True)
class _Error:
    status: int
    body: str


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)[1:-1].replace("\\", "\\\\").replace("'", "\\'")


class _Says:
    def __init__(self, translations: dict[str, dict[str, str]], source: str) -> None:
        self._translations = translations
        self._source = source
        self._variables: dict[str, str] = {}

    def body(self, code: str, key: str) -> str:
        variable = self._variables.setdefault(key, f"gw_say_{code.lower()}")
        return error_body(code, f"${variable}")

    def all(self) -> list[dict[str, Any]]:
        return [
            {
                "variable": variable,
                "source": _quoted(self._translations[self._source][key]),
                "translations": [
                    (code, _quoted(texts[key]))
                    for code, texts in self._translations.items()
                    if code != self._source and key in texts
                ],
            }
            for key, variable in self._variables.items()
        ]


def _env() -> Environment:
    templates = resources.files("atlas_gateway") / "templates"
    return Environment(
        loader=FileSystemLoader(str(templates)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        autoescape=False,
    )


class ConfigRenderer:
    def __init__(self, table: RouteTable) -> None:
        self.table = table
        self.translations = _translations()

    def lua_settings(self) -> dict[str, Any]:
        s = self.table.settings
        redis = s.ban.redis_target()
        return {
            "routes": {
                r.id: {"pending_password_ok": r.pending_password_ok}
                for r in self.table.routes()
                if r.mode is AuthMode.AUTH
            },
            "jwt": {
                "issuer": s.jwt.issuer,
                "audience": s.jwt.audience,
                "clock_skew": s.jwt.clock_skew,
                "max_len": s.jwt.max_len,
                "access_cookie": s.jwt.access_cookie,
                "csrf_cookie": s.jwt.csrf_cookie,
                "csrf_header": s.jwt.csrf_header,
            },
            "jwks": {
                "addr": s.ingress_host,
                "port": s.ingress_port,
                "host": s.internal_host(s.jwks.service),
                "path": s.jwks.path,
                "cache": s.jwks.cache,
                "refresh": s.jwks.refresh,
                "retry": s.jwks.retry,
                "kid_refetch_gap": s.jwks.kid_refetch_gap,
                "timeout_ms": s.jwks.timeout_ms,
            },
            "locales": {
                **asdict(s.locales),
                "addr": s.ingress_host,
                "port": s.ingress_port,
                "host": s.internal_host(s.jwks.service),
                "timeout_ms": s.jwks.timeout_ms,
            },
            "texts": self.translations,
            "ban": {
                "window": s.ban.window,
                "threshold": s.ban.threshold,
                "account_threshold": s.ban.account_threshold,
                "duration": s.ban.duration,
                "allow": list(s.ban.allow),
                **({"redis": asdict(redis)} if redis is not None else {}),
            },
        }

    def render(
        self,
        out: Path,
        *,
        install_dir: str,
        tls_hosts: set[str] | None = None,
    ) -> list[Path]:
        env = _env()
        s = self.table.settings
        tls_sites = [
            site for site in self.table.sites if tls_hosts is None or site.host in tls_hosts
        ]
        says = _Says(self.translations, s.locales.source)
        ctx = {
            "s": s,
            "install_dir": install_dir.rstrip("/"),
            "sites": self.table.sites,
            "tls_sites": tls_sites,
            "locations": plan(self.table),
            "redirects": self.table.redirects,
            "scrub_headers": SCRUB_HEADERS,
            "forbidden": FORBIDDEN_SEGMENTS,
            "errors": [_Error(st, says.body(code, key)) for st, code, key in _ERRORS],
            "invalid_path": says.body("INVALID_PATH", "request.invalidPath"),
            "not_found": says.body("NOT_FOUND", "request.notFound"),
        }
        ctx["says"] = says.all()
        out.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []

        def write(name: str, text: str, *, secret: bool = False) -> None:
            path = out / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if secret:
                path.unlink(missing_ok=True)
                path.touch(mode=0o600)
            path.write_text(text, encoding="utf-8")
            written.append(path)

        for name in ("nginx.conf", "sites.conf", "atlas-routes.conf", "errors.conf"):
            write(name, env.get_template(f"{name}.j2").render(**ctx))
        write(
            "vars.conf",
            (resources.files("atlas_gateway") / "templates" / "vars.conf").read_text(
                encoding="utf-8"
            ),
        )
        proxy_dir = resources.files("atlas_gateway") / "templates" / "proxy"
        for f in sorted(proxy_dir.iterdir(), key=lambda p: p.name):
            if f.name.endswith(".conf"):
                write(f"proxy/{f.name}", f.read_text(encoding="utf-8"))
        settings = json.dumps(self.lua_settings(), ensure_ascii=False, indent=2) + "\n"
        write("gateway.json", settings, secret=True)

        lua_src = Path(str(resources.files("atlas_gateway") / "lua"))
        lua_dst = out / "lua"
        if lua_dst.exists():
            shutil.rmtree(lua_dst)
        shutil.copytree(lua_src, lua_dst, ignore=shutil.ignore_patterns("*_test.lua"))
        written.extend(sorted(lua_dst.rglob("*.lua")))
        return written
