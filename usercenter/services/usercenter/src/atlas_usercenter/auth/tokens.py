from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass
from typing import TypedDict
from uuid import UUID

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from ..settings import UCSettings

__all__ = ["AccessClaims", "KeyRing", "TokenError", "keyring"]

logger = logging.getLogger(__name__)


class TokenError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class AccessClaims:
    user_uuid: UUID
    tenant_uuid: UUID
    session_uuid: UUID | None
    must_change_password: bool


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _raw(pub: Ed25519PublicKey) -> bytes:
    return pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def kid_of(pub: Ed25519PublicKey) -> str:
    return "k-" + hashlib.sha256(_raw(pub)).hexdigest()[:16]


class JwksKey(TypedDict):
    kty: str
    crv: str
    kid: str
    x: str
    use: str
    alg: str


class JwksOut(TypedDict):
    keys: list[JwksKey]


class KeyRing:
    def __init__(self, settings: UCSettings) -> None:
        self.settings = settings
        if settings.jwt_signing_key.strip():
            key = serialization.load_pem_private_key(settings.jwt_signing_key.encode(), None)
            if not isinstance(key, Ed25519PrivateKey):
                raise ValueError("ATLAS_UC_JWT_SIGNING_KEY 要是 Ed25519 私钥（PKCS#8 PEM）")
        else:
            logger.warning(
                "没配 ATLAS_UC_JWT_SIGNING_KEY：临时生成签名私钥，"
                "只适合单副本开发（重启后令牌失效）"
            )
            key = Ed25519PrivateKey.generate()
        self._signing = key
        self._refresh_key = hmac.digest(
            key.private_bytes(
                serialization.Encoding.Raw,
                serialization.PrivateFormat.Raw,
                serialization.NoEncryption(),
            ),
            b"atlas-uc:refresh-token",
            "sha256",
        )
        self.kid = kid_of(key.public_key())
        self._public: dict[str, Ed25519PublicKey] = {self.kid: key.public_key()}
        for kid, pem in (json.loads(settings.jwt_published_keys or "{}") or {}).items():
            pub = serialization.load_pem_public_key(pem.encode())
            if not isinstance(pub, Ed25519PublicKey):
                raise ValueError(f"jwt_published_keys 里的 {kid} 不是 Ed25519 公钥")
            self._public[kid] = pub

    def issue(
        self,
        user_uuid: UUID,
        tenant_uuid: UUID,
        session_uuid: UUID | None,
        must_change_password: bool,
    ) -> str:
        now = int(time.time())
        claims = {
            "iss": self.settings.jwt_issuer,
            "aud": self.settings.jwt_audience,
            "sub": str(user_uuid),
            "tid": str(tenant_uuid),
            "mcp": bool(must_change_password),
            "iat": now,
            "exp": now + self.settings.access_minutes * 60,
        }
        if session_uuid is not None:
            claims["sid"] = str(session_uuid)
        return jwt.encode(
            claims, self._signing, algorithm="EdDSA", headers={"kid": self.kid, "typ": "JWT"}
        )

    def next_refresh(self, current: str) -> str:
        return _b64url(hmac.digest(self._refresh_key, current.encode(), "sha256"))

    def verify(self, token: str) -> AccessClaims:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
            pub = self._public.get(kid) if isinstance(kid, str) else None
            if pub is None:
                raise TokenError("TOKEN_INVALID")
            claims = jwt.decode(
                token,
                pub,
                algorithms=["EdDSA"],
                audience=self.settings.jwt_audience,
                issuer=self.settings.jwt_issuer,
                leeway=30,
                options={"require": ["exp", "iat", "sub", "tid"]},
            )
            sid = claims.get("sid")
            return AccessClaims(
                UUID(claims["sub"]),
                UUID(claims["tid"]),
                UUID(sid) if sid else None,
                claims.get("mcp") is True,
            )
        except jwt.ExpiredSignatureError as exc:
            raise TokenError("TOKEN_EXPIRED") from exc
        except (jwt.PyJWTError, ValueError, TypeError) as exc:
            raise TokenError("TOKEN_INVALID") from exc

    def jwks(self) -> JwksOut:
        return {
            "keys": [
                {
                    "kty": "OKP",
                    "crv": "Ed25519",
                    "kid": kid,
                    "x": _b64url(_raw(pub)),
                    "use": "sig",
                    "alg": "EdDSA",
                }
                for kid, pub in self._public.items()
            ]
        }


_rings: dict[tuple[str, ...], KeyRing] = {}


def keyring(settings: UCSettings) -> KeyRing:
    key = (
        settings.jwt_signing_key,
        settings.jwt_published_keys,
        settings.jwt_issuer,
        settings.jwt_audience,
        str(settings.access_minutes),
    )
    ring = _rings.get(key)
    if ring is None:
        ring = _rings[key] = KeyRing(settings)
    return ring


def new_signing_key() -> tuple[str, str, str]:
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    public = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return kid_of(key.public_key()), private, public
