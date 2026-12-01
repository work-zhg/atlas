"""KMS 的加解密接口（c4-model/kms/code-client.html 的 KmsApi）：HTTP 实现和本地实现（local.py）。

    POST /v1/encrypt    {key, plaintext}   → {ciphertext}
    POST /v1/decrypt    {ciphertext}       → {plaintext}
    POST /v1/rewrap     {ciphertext}       → {ciphertext, rewrapped}
    POST /v1/data-keys  {key}              → {plaintext, ciphertext}

明文在线路上是 base64。调用方 = 请求头 X-Caller-App；KMS 只认写在密钥上的调用方。
★ 加解密接口只在集群内（API 网关不登记），所以不走代理（trust_env=False）。
"""

from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import Callable, Mapping
from typing import Any, Protocol

import httpx

from .errors import KmsError, KmsErrorKind

__all__ = ["HttpKmsApi", "KmsApi"]

logger = logging.getLogger(__name__)


class KmsApi(Protocol):
    async def encrypt(self, code: str, plaintext: bytes) -> str: ...

    async def decrypt(self, ciphertext: str) -> bytes: ...

    async def rewrap(self, ciphertext: str) -> str: ...

    async def data_key(self, code: str) -> tuple[bytes, str]: ...


#: 连不上时的重试间隔（秒）：重试两次
_BACKOFF = (0.2, 0.5)


class HttpKmsApi:
    """调集群里的 KMS。

    caller   出站写的 X-Caller-App：一般就是应用自己的应用编码；要和同一应用里的别的进程分开给操作时
             单独配一个（例如模型网关写 llm）
    headers  每次请求时取要透传的身份头（X-Tenant-Id、X-Uid），KMS 记进审计；
             应用一般从自己的请求上下文取
    """

    def __init__(
        self,
        base_url: str,
        caller: str,
        *,
        timeout: float = 5.0,
        headers: Callable[[], Mapping[str, str]] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not caller:
            raise ValueError("caller（X-Caller-App）不能为空")
        self.caller = caller
        self._identity = headers
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport, trust_env=False
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def _headers(self) -> dict[str, str]:
        passed = dict(self._identity() or {}) if self._identity else {}
        # 透传的只有身份；调用方永远是本进程自己
        return {
            **{
                k: v
                for k, v in passed.items()
                if k.lower() in ("x-tenant-id", "x-uid", "x-request-id")
            },
            "X-Caller-App": self.caller,
        }

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        last: Exception | None = None
        for attempt in range(len(_BACKOFF) + 1):
            if attempt:
                await asyncio.sleep(_BACKOFF[attempt - 1])
            try:
                r = await self._http.post(path, json=body, headers=self._headers())
            except httpx.TransportError as exc:
                last = exc
                continue
            if r.status_code in (502, 503, 504):
                last = KmsError(
                    KmsErrorKind.UNAVAILABLE,
                    f"KMS 暂时不可用（{r.status_code}）",
                    status=r.status_code,
                )
                continue
            return _result(r)
        logger.warning("KMS 连不上（%s，已重试 %d 次）：%s", path, len(_BACKOFF), last)
        raise KmsError(KmsErrorKind.UNAVAILABLE, f"KMS 连不上：{last}")

    async def encrypt(self, code: str, plaintext: bytes) -> str:
        data = await self._post("/v1/encrypt", {"key": code, "plaintext": _b64(plaintext)})
        return str(data["ciphertext"])

    async def decrypt(self, ciphertext: str) -> bytes:
        data = await self._post("/v1/decrypt", {"ciphertext": ciphertext})
        return base64.b64decode(data["plaintext"])

    async def rewrap(self, ciphertext: str) -> str:
        data = await self._post("/v1/rewrap", {"ciphertext": ciphertext})
        return str(data["ciphertext"])

    async def data_key(self, code: str) -> tuple[bytes, str]:
        data = await self._post("/v1/data-keys", {"key": code})
        return base64.b64decode(data["plaintext"]), str(data["ciphertext"])


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _result(r: httpx.Response) -> dict[str, Any]:
    if r.is_success:
        return r.json()  # type: ignore[no-any-return]
    try:
        payload = r.json()
    except ValueError:
        payload = {}
    code = str(payload.get("code") or f"HTTP_{r.status_code}")
    message = str(payload.get("message") or f"KMS 拒绝了请求（{r.status_code}）")
    if r.status_code >= 500:
        kind = KmsErrorKind.UNAVAILABLE
    elif r.status_code in (401, 403):
        kind = KmsErrorKind.DENIED
    elif code == "DECRYPT_FAILED":
        kind = KmsErrorKind.DECRYPT_FAILED
    else:
        kind = KmsErrorKind.INVALID
    raise KmsError(kind, message, code=code, status=r.status_code)
