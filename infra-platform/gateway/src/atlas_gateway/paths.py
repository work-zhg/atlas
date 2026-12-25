from __future__ import annotations

import re
from dataclasses import dataclass

from .model import Kind, Route, RouteTable, Service


def glob_regex(external: str) -> str:
    prefix = external.endswith("/")
    segs = external.strip("/").split("/")
    parts = ["[^/]+" if s == "*" else re.escape(s) for s in segs]
    return "^/" + "/".join(parts) + ("/" if prefix else "$")


@dataclass(frozen=True)
class Location:
    route: Route
    match: str
    external: str
    strip: str | None
    upstream_uri: str | None
    rewrite: str | None
    host: str

    @property
    def is_regex(self) -> bool:
        return self.match.startswith("~")

    @property
    def literal_len(self) -> int:
        return len(self.external.split("*", 1)[0])


def _location(route: Route, prefix: str, host: str, *, legacy_path: str | None = None) -> Location:
    external = legacy_path or (prefix + route.subpath)
    if route.is_glob:
        regex = glob_regex(external)
        rewrite = None
        if route.kind is Kind.API:
            rewrite = f"^{re.escape(prefix)}(/.*)$ $1 break"
        return Location(route, f"~ {regex}", external, prefix, None, rewrite, host)
    match = external if route.is_prefix else f"= {external}"
    upstream_uri = route.subpath if route.kind is Kind.API else None
    strip = None if legacy_path else (prefix if route.kind is Kind.API else None)
    return Location(route, match, external, strip, upstream_uri, None, host)


def service_locations(service: Service, internal_host: str) -> list[Location]:
    out: list[Location] = []
    prefixes = [f"/{service.name}"] + [f"/{n}" for n in service.legacy_names]
    for route in service.routes:
        for prefix in prefixes:
            out.append(_location(route, prefix, internal_host))
            if route.kind is Kind.UI and route.subpath == "/":
                for path in (prefix, f"{prefix}.txt"):
                    out.append(Location(route, f"= {path}", path, None, None, None, internal_host))
        for lp in route.legacy_paths:
            out.append(_location(route, "", internal_host, legacy_path=lp))
    return out


def plan(table: RouteTable) -> list[Location]:
    locs: list[Location] = []
    for s in table.services:
        locs.extend(service_locations(s, table.settings.internal_host(s.name)))
    regex = sorted((loc for loc in locs if loc.is_regex), key=lambda loc: -loc.literal_len)
    plain = sorted((loc for loc in locs if not loc.is_regex), key=lambda loc: loc.external)
    return plain + regex


def redirect_matches(source: str) -> tuple[str, str]:
    return f"= {source}", f"{source}/"
