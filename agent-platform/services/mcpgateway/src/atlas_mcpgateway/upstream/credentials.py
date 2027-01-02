from __future__ import annotations

import asyncio
import base64
import hashlib
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from ..errors import Invalid
from ..i18n import t

__all__ = ["BY_KIND", "CredentialType", "TokenCache", "UpstreamCredential", "hint"]

type CredentialType = Literal[
    "none", "apikey", "bearer", "header", "basic", "oauth2", "metadata", "mtls"
]

BY_KIND: dict[str, tuple[CredentialType, ...]] = {
    "mcp": ("none", "bearer", "header", "basic", "oauth2"),
    "rest": ("none", "apikey", "bearer", "basic", "oauth2"),
    "grpc": ("none", "metadata", "mtls"),
}
_REQUIRED: dict[CredentialType, tuple[str, ...]] = {
    "none": (),
    "apikey": ("key", "where"),
    "bearer": (),
    "header": ("key",),
    "basic": ("user",),
    "oauth2": ("token_url", "user"),
    "metadata": ("key",),
    "mtls": ("cert",),
}
_FIELDS = ("key", "where", "user", "token_url", "scope", "cert")


def hint(tail: str | None) -> str | None:
    return f"••••{tail}" if tail else None


def _validate(
    kind: str, raw: Mapping[str, Any], secret: str | None, *, previous: Mapping[str, Any] | None
) -> dict[str, Any]:
    kind_types = BY_KIND[kind]
    ctype = str(raw.get("type") or "none")
    if ctype not in kind_types:
        raise Invalid(
            t("credential.unsupported", kind=kind, ctype=ctype, kind_types=list(kind_types))
        )
    out: dict[str, Any] = {"type": ctype}
    for f in _FIELDS:
        value = raw.get(f)
        if isinstance(value, str) and value.strip():
            out[f] = value.strip()
    missing = [f for f in _REQUIRED[ctype] if f not in out]
    if missing:
        raise Invalid(t("credential.fieldsMissing", missing=list(missing)))
    if ctype == "apikey" and out["where"] not in ("header", "query"):
        raise Invalid(t("credential.badPlace"))
    keeps = previous is not None and previous.get("type") == ctype
    if ctype != "none" and not secret and not keeps:
        raise Invalid(t("credential.valueRequired"))
    return out


@dataclass(frozen=True)
class UpstreamCredential:
    type: str
    fields: Mapping[str, Any]
    secret: str | None = field(default=None, repr=False)
    sealed: str | None = field(default=None, repr=False)

    validate = staticmethod(_validate)

    @property
    def given(self) -> bool:
        return self.type != "none"

    @classmethod
    def of(
        cls,
        credential: Mapping[str, Any] | None,
        secret: str | None,
        *,
        sealed: str | None = None,
    ) -> UpstreamCredential:
        data = dict(credential or {})
        return cls(str(data.get("type") or "none"), data, secret, sealed)

    def get(self, name: str) -> str | None:
        value = self.fields.get(name)
        return str(value) if value else None

    async def http(self, tokens: TokenCache) -> tuple[dict[str, str], dict[str, str]]:
        secret = self.secret or ""
        match self.type:
            case "apikey":
                pair = {str(self.get("key")): secret}
                return ({}, pair) if self.get("where") == "query" else (pair, {})
            case "bearer":
                return {"Authorization": f"Bearer {secret}"}, {}
            case "header":
                return {str(self.get("key")): secret}, {}
            case "basic":
                raw = f"{self.get('user')}:{secret}".encode()
                return {"Authorization": f"Basic {base64.b64encode(raw).decode()}"}, {}
            case "oauth2":
                token = await tokens.token(
                    str(self.get("token_url")), str(self.get("user")), secret, self.get("scope")
                )
                return {"Authorization": f"Bearer {token}"}, {}
        return {}, {}

    def grpc_metadata(self) -> list[tuple[str, str]]:
        if self.type == "metadata":
            return [(str(self.get("key")).lower(), self.secret or "")]
        return []


class TokenCache:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http
        self._rows: dict[tuple[str, str, str | None, str], tuple[float, str]] = {}
        self._lock = asyncio.Lock()

    async def token(self, url: str, client_id: str, secret: str, scope: str | None) -> str:
        key = (url, client_id, scope, hashlib.sha256(secret.encode()).hexdigest())
        row = self._rows.get(key)
        if row is not None and row[0] > time.monotonic():
            return row[1]
        async with self._lock:
            row = self._rows.get(key)
            if row is not None and row[0] > time.monotonic():
                return row[1]
            form = {"grant_type": "client_credentials", "client_id": client_id}
            form["client_secret"] = secret
            if scope:
                form["scope"] = scope
            r = await self._http.post(url, data=form, timeout=15.0)
            if r.status_code >= 400:
                raise httpx.HTTPStatusError(
                    t("credential.oauthFailed", status=r.status_code), request=r.request, response=r
                )
            body = r.json()
            token = str(body["access_token"])
            ttl = float(body.get("expires_in") or 300)
            self._rows[key] = (time.monotonic() + max(ttl - 30, 10), token)
            return token
