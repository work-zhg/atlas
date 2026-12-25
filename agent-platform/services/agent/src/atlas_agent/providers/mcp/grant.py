from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_tenancy import TenantScope

from ...outbound import current_identity

if TYPE_CHECKING:
    from ...settings import Settings

__all__ = ["GRANT_HEADER", "identity_grant", "sign_identity_grant"]

GRANT_HEADER = "X-Identity-Grant"


def sign_identity_grant(
    secret: str, *, thread: UUID | str, auth_uid: UUID | str, uid: UUID | str, tenant: UUID | str
) -> str:
    payload = json.dumps(
        {"t": str(thread), "a": str(auth_uid), "u": str(uid), "tenant": str(tenant)},
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    body = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def identity_grant(settings: Settings, *, thread: UUID) -> str | None:
    secret = settings.mcp_identity_grant_secret
    ident = current_identity()
    if secret is None or ident is None:
        return None
    return sign_identity_grant(
        secret.get_secret_value(),
        thread=thread,
        auth_uid=ident.auth_uid or ident.uid,
        uid=ident.uid,
        tenant=TenantScope.require(),
    )
