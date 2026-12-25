from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

__all__ = [
    "hash_password",
    "hash_token",
    "new_app_key",
    "new_secret",
    "new_token",
    "verify_password",
]

_hasher = PasswordHasher()


_ARGON2_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="argon2")


async def hash_password(raw: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_ARGON2_POOL, _hasher.hash, raw)


def _verify(hashed: str, raw: str) -> bool:
    try:
        return _hasher.verify(hashed, raw)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


async def verify_password(hashed: str, raw: str) -> bool:
    return await asyncio.get_running_loop().run_in_executor(_ARGON2_POOL, _verify, hashed, raw)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_app_key() -> str:
    return "ap_" + secrets.token_hex(8)


def new_secret() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
