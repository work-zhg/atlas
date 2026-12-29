from __future__ import annotations

import hashlib
import hmac
import time
from collections.abc import Mapping

from .i18n import t
from .stamp import IDEMPOTENCY, OPERATION, OPERATOR, OPERATOR_NAME, OperatorStamp

__all__ = ["SIGNATURE", "TIMESTAMP", "SignatureError", "sign", "verify"]

TIMESTAMP = "X-Ops-Timestamp"
SIGNATURE = "X-Ops-Signature"

WINDOW = 300


class SignatureError(Exception):
    pass


_SIGNED_HEADERS = (OPERATOR, OPERATOR_NAME, OPERATION, IDEMPOTENCY)


def _header(headers: Mapping[str, str], name: str) -> str:
    return headers.get(name) or headers.get(name.lower()) or ""


def _canonical(
    method: str, path: str, timestamp: str, body: bytes, headers: Mapping[str, str]
) -> bytes:
    digest = hashlib.sha256(body).hexdigest()
    stamped = "\n".join(f"{name.lower()}:{_header(headers, name)}" for name in _SIGNED_HEADERS)
    return f"{method.upper()}\n{path}\n{timestamp}\n{digest}\n{stamped}".encode()


def sign(
    key: bytes,
    method: str,
    path: str,
    body: bytes = b"",
    *,
    stamp: OperatorStamp | None = None,
    at: int | None = None,
) -> dict[str, str]:
    stamped = stamp.to_headers() if stamp is not None else {}
    timestamp = str(int(time.time() if at is None else at))
    canonical = _canonical(method, path, timestamp, body, stamped)
    mac = hmac.new(key, canonical, hashlib.sha256).hexdigest()
    return {**stamped, TIMESTAMP: timestamp, SIGNATURE: mac}


def verify(
    key: bytes,
    method: str,
    path: str,
    body: bytes,
    headers: Mapping[str, str],
    *,
    now: float | None = None,
    window: int = WINDOW,
) -> None:
    timestamp = headers.get(TIMESTAMP) or headers.get(TIMESTAMP.lower())
    given = headers.get(SIGNATURE) or headers.get(SIGNATURE.lower())
    if not timestamp or not given:
        raise SignatureError(t("signature.missing"))
    try:
        at = int(timestamp)
    except ValueError as exc:
        raise SignatureError(t("signature.badTimestamp")) from exc
    if abs((time.time() if now is None else now) - at) > window:
        raise SignatureError(t("signature.expired"))
    canonical = _canonical(method, path, timestamp, body, headers)
    expected = hmac.new(key, canonical, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, given):
        raise SignatureError(t("signature.wrong"))
