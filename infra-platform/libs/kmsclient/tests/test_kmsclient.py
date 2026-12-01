"""客户端库：缓存 5 分钟、KMS 不可用时用旧值、被拒时丢掉旧值、seal / open、换新、HTTP 错误映射。"""

from __future__ import annotations

import asyncio
import base64
import json

import httpx
import pytest
from atlas_kmsclient import (
    HttpKmsApi,
    KmsClient,
    KmsError,
    KmsErrorKind,
    LocalKms,
    RewrapJob,
    SecretCache,
)
from pydantic import SecretStr


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FlakyApi:
    """包一层 LocalKms：可以让它「连不上」。"""

    def __init__(self) -> None:
        self.local = LocalKms()
        self.down = False

    def _check(self) -> None:
        if self.down:
            raise KmsError(KmsErrorKind.UNAVAILABLE, "连不上")

    async def encrypt(self, code: str, plaintext: bytes) -> str:
        self._check()
        return await self.local.encrypt(code, plaintext)

    async def decrypt(self, ciphertext: str) -> bytes:
        self._check()
        return await self.local.decrypt(ciphertext)

    async def rewrap(self, ciphertext: str) -> str:
        self._check()
        return await self.local.rewrap(ciphertext)

    async def data_key(self, code: str) -> tuple[bytes, str]:
        self._check()
        return await self.local.data_key(code)


def _decrypts(api: FlakyApi) -> int:
    return sum(1 for op, _ in api.local.calls if op == "decrypt")


async def test_round_trip_and_format() -> None:
    kms = KmsClient(LocalKms())
    ct = await kms.encrypt("model.account", "demo-ds-7f3a-a1f3")
    assert ct.startswith("kms:v1:model.account:1:")
    assert ct != await kms.encrypt("model.account", "demo-ds-7f3a-a1f3")  # 随机数不同
    secret = await kms.decrypt(ct)
    assert isinstance(secret, SecretStr)
    assert secret.get_secret_value() == "demo-ds-7f3a-a1f3"
    assert "demo" not in repr(secret) and "demo" not in str(secret)


async def test_tampered_ciphertext_fails() -> None:
    kms = KmsClient(LocalKms())
    ct = await kms.encrypt("model.account", "x")
    head, body = ct.rsplit(":", 1)
    bad = head + ":" + ("A" if body[0] != "A" else "B") + body[1:]
    for broken in (bad, ct.replace(":1:", ":2:"), "plain-text", ct[:-5]):
        with pytest.raises(KmsError) as e:
            await kms.decrypt(broken)
        assert e.value.kind is KmsErrorKind.DECRYPT_FAILED


async def test_cache_five_minutes_then_stale_on_outage() -> None:
    clock = Clock()
    api = FlakyApi()
    kms = KmsClient(api, cache=SecretCache(clock=clock))
    ct = await kms.encrypt("model.account", "k1")

    assert (await kms.decrypt(ct)).get_secret_value() == "k1"
    clock.now += 192  # 10:03:12
    await kms.decrypt(ct)
    assert _decrypts(api) == 1  # 缓存命中，不问 KMS

    clock.now += 208  # 10:06:40：到期，KMS 正好连不上 → 用旧值
    api.down = True
    assert (await kms.decrypt(ct)).get_secret_value() == "k1"
    clock.now += 30  # 1 分钟内不再试
    await kms.decrypt(ct)

    # 从没解过的：手上没有旧值，这次失败
    other = await api.local.encrypt("model.account", b"b2")
    with pytest.raises(KmsError) as e:
        await kms.decrypt(other)
    assert e.value.kind is KmsErrorKind.UNAVAILABLE

    clock.now += 60  # KMS 恢复：重新解，刷新缓存
    api.down = False
    before = _decrypts(api)
    await kms.decrypt(ct)
    assert _decrypts(api) == before + 1


async def test_denied_after_expiry_drops_old_value() -> None:
    clock = Clock()
    api = FlakyApi()
    kms = KmsClient(api, cache=SecretCache(clock=clock))
    ct = await kms.encrypt("model.account", "k1")
    await kms.decrypt(ct)
    api.local.disable("model.account", 1)
    await kms.decrypt(ct)  # 5 分钟内照样用缓存
    clock.now += 301
    with pytest.raises(KmsError) as e:
        await kms.decrypt(ct)
    assert e.value.kind is KmsErrorKind.DENIED
    api.down = True  # 被拒之后旧值作废：KMS 再连不上也不能用
    with pytest.raises(KmsError):
        await kms.decrypt(ct)


async def test_concurrent_decrypts_ask_once() -> None:
    api = FlakyApi()
    kms = KmsClient(api)
    ct = await kms.encrypt("model.account", "k1")
    out = await asyncio.gather(*(kms.decrypt(ct) for _ in range(20)))
    assert {s.get_secret_value() for s in out} == {"k1"}
    assert _decrypts(api) == 1


async def test_seal_open_large_data() -> None:
    local = LocalKms()
    kms = KmsClient(local)
    data = bytes(range(256)) * 4096  # 1 MB
    with pytest.raises(KmsError) as e:
        await kms.encrypt("atlas.browser-state", data)
    assert e.value.kind is KmsErrorKind.INVALID
    blob = await kms.seal("atlas.browser-state", data)
    assert data not in blob
    assert await kms.open(blob) == data
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(KmsError) as e:
        await kms.open(tampered)
    assert e.value.kind is KmsErrorKind.DECRYPT_FAILED
    local.disable("atlas.browser-state", 1)  # 停用数据密钥的版本，大文件也跟着解不开
    with pytest.raises(KmsError) as e:
        await kms.open(blob)
    assert e.value.kind is KmsErrorKind.DENIED


async def test_rewrap_job_only_saves_changed_rows() -> None:
    local = LocalKms()
    kms = KmsClient(local)
    rows = {i: await kms.encrypt("model.account", f"key-{i}") for i in range(5)}
    assert local.rotate("model.account") == 2
    rows[5] = await kms.encrypt("model.account", "key-5")  # 已经是 v2
    saved: dict[int, str] = {}

    async def save(i: int, ct: str) -> None:
        saved[i] = ct
        rows[i] = ct

    assert await RewrapJob(kms).run(list(rows.items()), save, batch=2) == 5
    assert set(saved) == {0, 1, 2, 3, 4}
    assert all(":model.account:2:" in ct for ct in rows.values())
    assert [(await kms.decrypt(rows[i])).get_secret_value() for i in range(6)] == [
        f"key-{i}" for i in range(6)
    ]
    assert await RewrapJob(kms).run(list(rows.items()), save) == 0  # 再跑一次什么都不写


# ───────────────────────────── HTTP


def _transport(handler):  # type: ignore[no-untyped-def]
    return httpx.MockTransport(handler)


async def test_http_api_wire_and_headers() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        body = json.loads(req.content)
        if req.url.path == "/v1/encrypt":
            assert base64.b64decode(body["plaintext"]) == "秘密".encode()
            return httpx.Response(200, json={"ciphertext": "kms:v1:a.b:1:xx"})
        return httpx.Response(200, json={"plaintext": base64.b64encode(b"ok").decode()})

    api = HttpKmsApi(
        "http://kms",
        "mcp-gateway",
        headers=lambda: {"X-Tenant-Id": "t1", "X-Uid": "u1", "X-Caller-App": "atlas"},
        transport=_transport(handler),
    )
    kms = KmsClient(api)
    assert await kms.encrypt("a.b", "秘密") == "kms:v1:a.b:1:xx"
    assert (await kms.decrypt("kms:v1:a.b:1:xx")).get_secret_value() == "ok"
    h = seen[0].headers
    assert h["x-caller-app"] == "mcp-gateway"  # 调用方永远是本进程，透传的头改不了它
    assert h["x-tenant-id"] == "t1" and h["x-uid"] == "u1"
    await kms.aclose()


@pytest.mark.parametrize(
    ("status", "code", "kind"),
    [
        (403, "NOT_GRANTED", KmsErrorKind.DENIED),
        (401, "NO_CALLER", KmsErrorKind.DENIED),
        (400, "DECRYPT_FAILED", KmsErrorKind.DECRYPT_FAILED),
        (413, "TOO_LARGE", KmsErrorKind.INVALID),
        (500, "AUDIT_FAILED", KmsErrorKind.UNAVAILABLE),
    ],
)
async def test_http_error_mapping(status: int, code: str, kind: KmsErrorKind) -> None:
    api = HttpKmsApi(
        "http://kms",
        "llm",
        transport=_transport(lambda _: httpx.Response(status, json={"code": code, "message": "m"})),
    )
    with pytest.raises(KmsError) as e:
        await api.decrypt("kms:v1:a.b:1:xx")
    assert e.value.kind is kind and e.value.code == code


async def test_http_retries_connect_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import atlas_kmsclient.api as mod

    monkeypatch.setattr(mod, "_BACKOFF", (0, 0))
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise httpx.ConnectError("refused", request=req)
        return httpx.Response(200, json={"ciphertext": "kms:v1:a.b:1:xx"})

    api = HttpKmsApi("http://kms", "llm", transport=_transport(handler))
    assert await api.encrypt("a.b", b"x") == "kms:v1:a.b:1:xx"
    assert calls == 3

    calls = -10
    with pytest.raises(KmsError) as e:
        await api.encrypt("a.b", b"x")
    assert e.value.kind is KmsErrorKind.UNAVAILABLE
