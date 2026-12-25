from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from uuid import UUID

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
        raise GrantInvalid("网关没有配置身份凭据的密钥，不认身份凭据")
    body, _, sig = token.strip().partition(".")
    if not body or not sig:
        raise GrantInvalid("身份凭据格式不对")
    if not hmac.compare_digest(sig, _digest(secret, body)):
        raise GrantInvalid("身份凭据签名不对")
    try:
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        grant = IdentityGrant(
            thread=str(data.get("t") or ""),
            auth_uid=str(data["a"]),
            uid=str(data.get("u") or data["a"]),
            tenant=UUID(str(data["tenant"])),
        )
    except (binascii.Error, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise GrantInvalid("身份凭据内容不全") from exc
    if not grant.auth_uid:
        raise GrantInvalid("身份凭据里没有按谁判")
    if grant.tenant != tenant:
        raise GrantInvalid("身份凭据的租户和 Key 所在的租户不一致")
    return grant
