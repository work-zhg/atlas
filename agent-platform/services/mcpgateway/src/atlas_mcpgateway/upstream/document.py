from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
import yaml

from ..i18n import t
from . import AuthHint, ConnectProblem, DiscoveryFailed, describe_error

__all__ = ["METHODS", "ApiDocument", "fetch", "load", "read"]

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
_MAX_REDIRECTS = 5


class ApiDocument:
    def __init__(self, raw: Mapping[str, Any], *, url: str = "") -> None:
        self.raw = raw
        self._url = url

    @property
    def swagger2(self) -> bool:
        return str(self.raw.get("swagger") or "").startswith("2")

    @property
    def title(self) -> str:
        return self._info("title")

    @property
    def about(self) -> str:
        return self._info("description")

    def _info(self, name: str) -> str:
        info = self.raw.get("info")
        return str(info.get(name) or "").strip() if isinstance(info, dict) else ""

    @property
    def base_url(self) -> str:
        found = urljoin(self._url, self._written_base()) if self._url else self._written_base()
        parts = urlsplit(found)
        usable = parts.scheme in ("http", "https") and parts.netloc
        return found.rstrip("/") if usable else ""

    def _written_base(self) -> str:
        if self.swagger2:
            host = str(self.raw.get("host") or "")
            path = str(self.raw.get("basePath") or "/")
            schemes = self.raw.get("schemes") or ["https"]
            scheme = "https" if "https" in schemes else str(schemes[0])
            return f"{scheme}://{host}{path}" if host else path
        servers = self.raw.get("servers")
        first = servers[0] if isinstance(servers, list) and servers else {}
        if not isinstance(first, dict):
            return "/"
        url = str(first.get("url") or "/")
        for name, spec in (first.get("variables") or {}).items():
            url = url.replace(f"{{{name}}}", str((spec or {}).get("default") or ""))
        return url

    @property
    def wants(self) -> AuthHint | None:
        schemes = self._schemes()
        for name in self._used_schemes():
            hint = _hint(schemes.get(name) or {})
            if hint is not None:
                return hint
        return None

    def _schemes(self) -> Mapping[str, Any]:
        if self.swagger2:
            return self.raw.get("securityDefinitions") or {}
        return (self.raw.get("components") or {}).get("securitySchemes") or {}

    def _used_schemes(self) -> list[str]:
        operations = [
            item[method.lower()]
            for item in self.raw["paths"].values()
            if isinstance(item, dict)
            for method in METHODS
            if isinstance(item.get(method.lower()), dict)
        ]
        needs = [self.raw.get("security"), *(op.get("security") for op in operations)]
        return list(dict.fromkeys(name for need in needs for one in need or () for name in one))


def _hint(scheme: Mapping[str, Any]) -> AuthHint | None:
    kind = scheme.get("type")
    if kind == "basic" or (kind == "http" and str(scheme.get("scheme")).lower() == "basic"):
        return AuthHint("basic")
    if kind == "http":
        return AuthHint("bearer")
    if kind == "apiKey" and scheme.get("in") in ("header", "query"):
        return AuthHint("apikey", key=str(scheme.get("name") or ""), where=str(scheme["in"]))
    if kind == "oauth2":
        flow = (scheme.get("flows") or {}).get("clientCredentials") or scheme
        url = flow.get("tokenUrl")
        return AuthHint("oauth2", token_url=str(url)) if url else AuthHint("bearer")
    return None


async def fetch(
    http: httpx.AsyncClient,
    url: str,
    *,
    headers: Mapping[str, str],
    query: Mapping[str, str],
    with_credential: bool = False,
    timeout_s: float = 15.0,
) -> ApiDocument:
    try:
        r = await _follow(http, url, headers=headers, query=query, timeout_s=timeout_s)
    except httpx.HTTPError as exc:
        raise DiscoveryFailed(t("rest.definitionFailed", exc=describe_error(exc))) from exc
    if r.status_code in (401, 403):
        raise DiscoveryFailed(
            t("rest.definitionStatus", status=r.status_code),
            ConnectProblem.refused(with_credential=with_credential),
            AuthHint.of(r.headers.get("www-authenticate")),
        )
    if r.status_code >= 500:
        raise DiscoveryFailed(t("rest.definitionStatus", status=r.status_code))
    if r.status_code >= 300:
        raise DiscoveryFailed(
            t("rest.definitionStatus", status=r.status_code), ConnectProblem.NOT_API_DOCUMENT
        )
    return load(r.text, url=str(r.url))


async def _follow(
    http: httpx.AsyncClient,
    url: str,
    *,
    headers: Mapping[str, str],
    query: Mapping[str, str],
    timeout_s: float,
) -> httpx.Response:
    r = await http.get(url, headers=dict(headers), params=dict(query), timeout=timeout_s)
    # 逐个：一次跳转的地址来自上一次的回应
    for _ in range(_MAX_REDIRECTS):
        if r.next_request is None:
            break
        following = r.next_request.url
        sent = dict(headers) if _same_site(r.url, following) else {}
        r = await http.get(following, headers=sent, timeout=timeout_s)
    return r


def _same_site(one: httpx.URL, other: httpx.URL) -> bool:
    if (one.scheme, one.host, one.port) == (other.scheme, other.host, other.port):
        return True
    upgraded = (one.scheme, other.scheme) == ("http", "https")
    return upgraded and one.host == other.host and one.port is None and other.port is None


def read(file: bytes) -> ApiDocument:
    try:
        return load(file.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise DiscoveryFailed(t("rest.unreadable"), ConnectProblem.NOT_API_DOCUMENT) from exc


def load(text: str, *, url: str = "") -> ApiDocument:
    try:
        doc = json.loads(text)
    except ValueError:
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise DiscoveryFailed(t("rest.unreadable"), ConnectProblem.NOT_API_DOCUMENT) from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("paths"), dict):
        raise DiscoveryFailed(t("rest.notOpenApi"), ConnectProblem.NOT_API_DOCUMENT)
    return ApiDocument(doc, url=url)
