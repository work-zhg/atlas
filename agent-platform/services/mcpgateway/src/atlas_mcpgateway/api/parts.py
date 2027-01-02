from __future__ import annotations

import base64
from typing import Any

from ..errors import Invalid
from ..i18n import t
from ..upstream.credentials import UpstreamCredential
from ..upstream.kinds import ServiceKind
from .schemas import CredentialIn

__all__ = ["credential_of", "file_of"]


def credential_of(kind: ServiceKind, body: CredentialIn | None) -> UpstreamCredential | None:
    if body is None:
        return None
    raw: dict[str, Any] = body.model_dump(exclude={"secret"})
    secret = (body.secret or "").strip() or None
    return UpstreamCredential.of(
        UpstreamCredential.validate(kind, raw, secret, previous=None), secret
    )


def file_of(raw: str | None) -> bytes | None:
    if not raw:
        return None
    try:
        return base64.b64decode(raw, validate=True)
    except ValueError as exc:
        raise Invalid(t("service.fileNotBase64")) from exc
