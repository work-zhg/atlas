"""密文格式与 AEAD（c4-model/kms/code-crypto.html 的 Ciphertext、AeadCipher）。

    kms:v1:<密钥编码>:<版本号>:<base64url( 随机数 12 字节 | 密文 | 校验码 16 字节 )>
    └─格式版本─┘

附加数据（参与校验、不加密）= 密文头「kms:v1:<编码>:<版本>」，不带加密上下文。
密文头或正文改了一个字，重新算的校验码都对不上。整条抄到别的行照样能解：防挪用靠应用库的写权限。
"""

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
    """不是 KMS 的密文：段数不对、版本号不是数字、正文不是 base64、太短。"""


class OpenFailed(ValueError):
    """校验码对不上：密文头或正文被改过。"""


@dataclass(frozen=True)
class Ciphertext:
    code: str
    version: int
    #: 随机数 | 密文 | 校验码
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
    """AES-256-GCM + 12 字节随机数。同一明文加密两次结果也不同。"""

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
