from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from uuid import UUID

from ..i18n import t

__all__ = ["GRANT_HEADER", "GrantInvalid", "IdentityGrant", "sign", "verify"]

GRANT_HEADER = "x-identity-grant"


class GrantInvalid(Exception):
    pass


@dataclass(frozen=True)
class IdentityGrant:
    thread: str
    auth_uid: str
    uid: str
    tenant: UUID


def _digest(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


def sign(secret: str, *, thread: str, auth_uid: str, uid: str, tenant: UUID) -> str:
    payload = json.dumps(
        {"t": thread, "a": auth_uid, "u": uid, "tenant": str(tenant)},
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    body = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    return f"{body}.{_digest(secret, body)}"


def verify(secret: str, token: str, *, tenant: UUID) -> IdentityGrant:
    if not secret:
        raise GrantInvalid(t("identity.noSecret"))
    body, _, sig = token.strip().partition(".")
    if not body or not sig:
        raise GrantInvalid(t("identity.badFormat"))
    if not hmac.compare_digest(sig, _digest(secret, body)):
        raise GrantInvalid(t("identity.badSignature"))
    try:
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        grant = IdentityGrant(
            thread=str(data.get("t") or ""),
            auth_uid=str(data["a"]),
            uid=str(data.get("u") or data["a"]),
            tenant=UUID(str(data["tenant"])),
        )
    except (binascii.Error, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise GrantInvalid(t("identity.incomplete")) from exc
    if not grant.auth_uid:
        raise GrantInvalid(t("identity.noBasis"))
    if grant.tenant != tenant:
        raise GrantInvalid(t("identity.otherTenant"))
    return grant
