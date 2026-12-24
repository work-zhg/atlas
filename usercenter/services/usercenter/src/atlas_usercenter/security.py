"""口令散列、令牌与密钥。

★ 明文密码 / Secret 只出现在一次响应里：不写日志、不写审计、不落库（用户设计 §08）。
"""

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


# ★ argon2 一次要几十到上百毫秒 CPU、64MiB 内存：放专用线程池（算的时候释放 GIL）。原先同步跑在
#   事件循环里，登录高峰时整个用户中心谁都不理，下游每个请求都在等它（多人验证 2026-12-14 #1）。
#   专用池：同时算的个数有上限（内存可控），也不挤占默认线程池（DNS 解析等也用它）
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
    """会话令牌：32 字节随机，Base64URL。"""
    return secrets.token_urlsafe(32)


def hash_token(raw: str) -> str:
    """令牌与 App Secret 本身高熵，存 SHA-256 即可，无需慢哈希（应用接入设计 §07）。"""
    return hashlib.sha256(raw.encode()).hexdigest()


def new_app_key() -> str:
    return "ap_" + secrets.token_hex(8)


def new_secret() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
