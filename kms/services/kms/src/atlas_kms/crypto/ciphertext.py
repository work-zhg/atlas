from __future__ import annotations

import base64
import binascii
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

__all__ = ["FORMAT", "AeadCipher", "Ciphertext", "MalformedCiphertext", "OpenFailed"]

FORMAT = "v1"
_PREFIX = f"kms:{FORMAT}"
_NONCE = 12
_TAG = 16


class MalformedCiphertext(ValueError):
    pass


class OpenFailed(ValueError):
    pass


@dataclass(frozen=True)
class Ciphertext:
    code: str
    version: int
    body: bytes

    def header(self) -> bytes:
        return f"{_PREFIX}:{self.code}:{self.version}".encode()

    def __str__(self) -> str:
        text = base64.urlsafe_b64encode(self.body).decode().rstrip("=")
        return f"{_PREFIX}:{self.code}:{self.version}:{text}"

    @classmethod
    def parse(cls, text: str) -> Ciphertext:
        parts = (text or "").strip().split(":")
        if len(parts) != 5 or f"{parts[0]}:{parts[1]}" != _PREFIX:
            raise MalformedCiphertext("format")
        code, version, body = parts[2], parts[3], parts[4]
        if not code or not version.isdigit() or int(version) < 1:
            raise MalformedCiphertext("header")
        try:
            raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        except (binascii.Error, ValueError) as exc:
            raise MalformedCiphertext("body") from exc
        if len(raw) < _NONCE + _TAG:
            raise MalformedCiphertext("short")
        return cls(code, int(version), raw)


class AeadCipher:
    @staticmethod
    def seal(material: bytes, plain: bytes, header: bytes) -> bytes:
        nonce = os.urandom(_NONCE)
        return nonce + AESGCM(material).encrypt(nonce, plain, header)

    @staticmethod
    def open(material: bytes, body: bytes, header: bytes) -> bytes:
        try:
            return AESGCM(material).decrypt(body[:_NONCE], body[_NONCE:], header)
        except (InvalidTag, ValueError) as exc:
            raise OpenFailed("tag") from exc
