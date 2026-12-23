"""口令的 SCRAM 摘要：改口令时发给数据库的是摘要，不是口令本身。

★ 直接写 ALTER ROLE … PASSWORD '原文' 的话，原文会进数据库的语句日志。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

__all__ = ["new_password", "scram_verifier"]

_ITERATIONS = 4096


def new_password() -> str:
    return secrets.token_urlsafe(32)


def scram_verifier(password: str, *, salt: bytes | None = None) -> str:
    """PostgreSQL 认的格式：SCRAM-SHA-256$<次数>:<盐>$<StoredKey>:<ServerKey>（RFC 5802）。"""
    salt = salt or os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITERATIONS)
    client = hmac.digest(salted, b"Client Key", "sha256")
    server = hmac.digest(salted, b"Server Key", "sha256")

    def b64(raw: bytes) -> str:
        return base64.b64encode(raw).decode()

    stored = hashlib.sha256(client).digest()
    return f"SCRAM-SHA-256${_ITERATIONS}:{b64(salt)}${b64(stored)}:{b64(server)}"
