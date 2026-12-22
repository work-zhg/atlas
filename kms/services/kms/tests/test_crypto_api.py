"""加解密接口：认调用方、查授权、密文格式、改了解不开、抄了能解、轮换与换新、版本状态、数据密钥、审计。"""

from __future__ import annotations

import base64

from atlas_kms.audit import AuditEvent
from atlas_kms.db.session import get_sessionmaker
from atlas_kms.material import KeyMaterial
from conftest import Env
from sqlalchemy import select, update


def _plain(r) -> str:  # type: ignore[no-untyped-def]
    return base64.b64decode(r.json()["plaintext"]).decode()


async def _events() -> list[AuditEvent]:
    async with get_sessionmaker()() as s:
        return list(await s.scalars(select(AuditEvent).order_by(AuditEvent.id)))


MODEL = {"model-gateway": ["encrypt", "decrypt", "rewrap"], "llm": ["decrypt"]}


async def test_encrypt_decrypt_and_grants(env: Env) -> None:
    await env.create_key("model.account", MODEL)
    r = await env.encrypt("model-gateway", "model.account", "demo-ds-7f3a-a1f3")
    assert r.status_code == 200, r.text
    ct = r.json()["ciphertext"]
    assert ct.startswith("kms:v1:model.account:1:") and r.json()["version"] == 1
    assert "demo" not in ct

    tenant = "00000000-0000-0000-0000-0000000000c3"
    r = await env.decrypt("llm", ct, **{"X-Tenant-Id": tenant})
    assert r.status_code == 200 and _plain(r) == "demo-ds-7f3a-a1f3"
    assert r.headers["cache-control"] == "no-store"

    # 模型网关只能解密、不能写
    r = await env.encrypt("llm", "model.account", "x")
    assert r.status_code == 403 and r.json()["code"] == "NOT_GRANTED"
    # 不在密钥上的调用方、拼错的编码：同样的 403
    r = await env.decrypt("bench", ct)
    assert r.status_code == 403 and r.json()["code"] == "NOT_GRANTED"
    r = await env.encrypt("model-gateway", "model.acount", "x")
    assert r.status_code == 403 and r.json()["code"] == "NOT_GRANTED"
    # 没写调用方 401；经 API 网关来的 403
    r = await env.http.post("/v1/decrypt", json={"ciphertext": ct})
    assert r.status_code == 401 and r.json()["code"] == "NO_CALLER"
    r = await env.decrypt("gateway", ct)
    assert r.status_code == 403 and r.json()["code"] == "GATEWAY_CANNOT_CRYPT"

    crypto = [e for e in await _events() if e.category == "crypto"]
    got = [(e.action, e.caller_code, e.outcome, e.reason) for e in crypto]
    assert got == [
        ("encrypt", "model-gateway", "ok", None),
        ("decrypt", "llm", "ok", None),
        ("encrypt", "llm", "denied", "not_granted"),
        ("decrypt", "bench", "denied", "not_granted"),
        ("encrypt", "model-gateway", "denied", "key_not_found"),
        ("decrypt", None, "denied", "no_caller"),
        ("decrypt", "gateway", "denied", "gateway"),
    ]
    assert str(crypto[1].tenant_uuid) == tenant and crypto[1].version == 1
    assert crypto[4].key_code == "model.acount" and crypto[4].key_uuid is None
    # 审计里没有明文，也没有密文
    assert all(e.params is None for e in crypto)


async def test_tampered_fails_copied_decrypts(env: Env) -> None:
    await env.create_key("model.account", MODEL)
    ct = (await env.encrypt("model-gateway", "model.account", "k-a1")).json()["ciphertext"]
    head, body = ct.rsplit(":", 1)
    flipped = head + ":" + ("A" if body[3] != "A" else "B").join([body[:3], body[4:]])
    for bad in (
        flipped,
        ct.replace(":1:", ":2:"),
        "kms:v1:model.account:x:abc",
        "not-a-ciphertext",
        ct[:40],
    ):
        r = await env.decrypt("llm", bad)
        assert r.status_code == 400, bad
        assert r.json()["code"] == "DECRYPT_FAILED"
        assert "被改过" in r.json()["message"]  # 不说是哪种原因
    reasons = [e.reason for e in await _events() if e.outcome == "failed"]
    assert set(reasons) <= {"tag_mismatch", "version_not_found", "malformed"} and len(reasons) == 5

    # 整条抄到别的行：密文一个字没变，照样解得开（防挪用靠应用库的写权限）
    copied = str(ct)
    r = await env.decrypt("llm", copied)
    assert r.status_code == 200 and _plain(r) == "k-a1"


async def test_too_large_and_data_key(env: Env) -> None:
    await env.create_key("atlas.browser-state", {"atlas": ["encrypt", "decrypt", "data_key"]})
    r = await env.encrypt("atlas", "atlas.browser-state", b"x" * (32 * 1024 + 1))
    assert r.status_code == 413 and r.json()["code"] == "TOO_LARGE"
    r = await env.encrypt("atlas", "atlas.browser-state", b"x" * (32 * 1024))
    assert r.status_code == 200

    r = await env.http.post(
        "/v1/data-keys", json={"key": "atlas.browser-state"}, headers=env.caller("atlas")
    )
    assert r.status_code == 200
    dk = base64.b64decode(r.json()["plaintext"])
    assert len(dk) == 32
    r2 = await env.decrypt("atlas", r.json()["ciphertext"])
    assert base64.b64decode(r2.json()["plaintext"]) == dk


async def test_rotate_rewrap_and_version_states(env: Env) -> None:
    key = await env.create_key("model.account", {**MODEL, "rewrap-job": ["rewrap"]})
    kid = key["id"]
    v1 = (await env.encrypt("model-gateway", "model.account", "old")).json()["ciphertext"]

    r = await env.http.post(f"/v1/keys/{kid}/rotate", headers=env.as_(env.writer))
    assert r.status_code == 200 and r.json()["primary_version"] == 2
    states = {v["version"]: v["state"] for v in r.json()["versions"]}
    assert states == {2: "primary", 1: "enabled"}

    v2 = (await env.encrypt("model-gateway", "model.account", "new")).json()["ciphertext"]
    assert ":model.account:2:" in v2
    assert _plain(await env.decrypt("llm", v1)) == "old"  # 旧密文照样能解

    # 换新：只要换新授权，不要解密授权；已是主版本的原样返回
    r = await env.rewrap("rewrap-job", v1)
    assert r.status_code == 200 and r.json()["rewrapped"] is True
    v1_new = r.json()["ciphertext"]
    assert ":model.account:2:" in v1_new and _plain(await env.decrypt("llm", v1_new)) == "old"
    r = await env.rewrap("rewrap-job", v2)
    assert r.json() == {"ciphertext": v2, "version": 2, "rewrapped": False}
    assert (await env.decrypt("rewrap-job", v1)).status_code == 403

    # 主版本不能停用
    r = await env.http.post(f"/v1/keys/{kid}/versions/2/disable", headers=env.as_(env.writer))
    assert r.status_code == 409 and r.json()["code"] == "PRIMARY_VERSION"
    # 停用 v1：解密、换新都拒；可以恢复
    r = await env.http.post(f"/v1/keys/{kid}/versions/1/disable", headers=env.as_(env.writer))
    assert r.status_code == 200
    r = await env.decrypt("llm", v1)
    assert r.status_code == 403 and r.json()["code"] == "VERSION_UNUSABLE"
    assert r.json()["details"] == {"version": 1, "state": "disabled"}
    assert (await env.rewrap("rewrap-job", v1)).status_code == 403
    detail = (await env.http.get(f"/v1/keys/{kid}", headers=env.as_(env.reader))).json()
    v1row = next(v for v in detail["versions"] if v["version"] == 1)
    assert v1row["denied_since_disabled"] == 2 and v1row["last_read"]

    r = await env.http.post(f"/v1/keys/{kid}/versions/1/enable", headers=env.as_(env.writer))
    assert r.status_code == 200 and _plain(await env.decrypt("llm", v1)) == "old"


async def test_batch_decrypt_and_rewrap(env: Env) -> None:
    """逐条给结果，一条没成不影响别的；审计一条一行；查库次数不随条数增长。"""
    from atlas_kms.db.session import get_engine
    from sqlalchemy import event

    ops = {"atlas": ["encrypt", "decrypt", "rewrap"]}
    key = await env.create_key("atlas.credential", ops)
    await env.create_key("atlas.sandbox-token", ops)
    await env.create_key("uc.webhook", {"usercenter": ["encrypt", "decrypt"]})

    async def seal(code: str, text: str, caller: str = "atlas") -> str:
        return (await env.encrypt(caller, code, text)).json()["ciphertext"]

    v1 = [await seal("atlas.credential", f"机密 {i}") for i in range(6)]
    other = await seal("atlas.sandbox-token", "令牌")
    foreign = await seal("uc.webhook", "别人的", "usercenter")
    await env.http.post(f"/v1/keys/{key['id']}/rotate", headers=env.as_(env.owner))
    v2 = await seal("atlas.credential", "新的")
    broken = v1[0][:-6] + ("AAAAAA" if v1[0][-6:] != "AAAAAA" else "BBBBBB")

    async def post(path: str, texts: list[str]) -> tuple[int, dict]:  # type: ignore[type-arg]
        seen: list[str] = []

        def count(_c: object, _cur: object, statement: str, *_: object) -> None:
            seen.append(statement)

        env.app.state.kms.materials._entries.clear()  # 模拟刚重启：材料也要从库里取
        engine = get_engine().sync_engine
        event.listen(engine, "before_cursor_execute", count)
        try:
            r = await env.http.post(path, json={"ciphertexts": texts}, headers=env.caller("atlas"))
        finally:
            event.remove(engine, "before_cursor_execute", count)
        assert r.status_code == 200, r.text
        return len(seen), r.json()

    before = len(await _events())
    one, _ = await post("/v1/decrypt/batch", v1[:1])
    many, body = await post("/v1/decrypt/batch", [*v1, other, v2, foreign, broken, "不是密文"])
    assert many == one
    items = body["items"]
    plain = [base64.b64decode(i["plaintext"]).decode() for i in items[:8]]
    assert plain == [*(f"机密 {i}" for i in range(6)), "令牌", "新的"]
    assert [i["error"]["status"] for i in items[8:]] == [403, 400, 400]
    assert [i["error"]["code"] for i in items[8:]] == [
        "NOT_GRANTED", "DECRYPT_FAILED", "DECRYPT_FAILED",
    ]  # fmt: skip
    events = (await _events())[before + 1 :]
    assert [(e.key_code, e.version, e.outcome, e.reason) for e in events] == [
        *(("atlas.credential", 1, "ok", None) for _ in range(6)),
        ("atlas.sandbox-token", 1, "ok", None),
        ("atlas.credential", 2, "ok", None),
        ("uc.webhook", 1, "denied", "not_granted"),
        ("atlas.credential", 1, "failed", "tag_mismatch"),
        (None, None, "failed", "malformed"),
    ]

    one, _ = await post("/v1/rewrap/batch", v1[:1])
    many, body = await post("/v1/rewrap/batch", [*v1, v2, foreign])
    assert many == one
    assert [i["rewrapped"] for i in body["items"][:7]] == [True] * 6 + [False]
    assert body["items"][6]["ciphertext"] == v2
    assert body["items"][7]["error"]["code"] == "NOT_GRANTED"
    renewed = [i["ciphertext"] for i in body["items"][:6]]
    assert all(":atlas.credential:2:" in ct for ct in renewed)
    _, body = await post("/v1/decrypt/batch", renewed)
    assert [base64.b64decode(i["plaintext"]).decode() for i in body["items"]] == plain[:6]

    # 认不出调用方：整个请求被拒，每条照样记审计；条数有上限；空的什么都不做
    before = len(await _events())
    r = await env.http.post("/v1/decrypt/batch", json={"ciphertexts": v1[:3]})
    assert r.status_code == 401 and r.json()["code"] == "NO_CALLER"
    denied = (await _events())[before:]
    assert [(e.outcome, e.reason) for e in denied] == [("denied", "no_caller")] * 3
    r = await env.http.post(
        "/v1/decrypt/batch", json={"ciphertexts": ["x"] * 101}, headers=env.caller("atlas")
    )
    assert r.status_code == 422
    assert (await post("/v1/decrypt/batch", []))[1] == {"items": []}


async def test_batch_encrypt(env: Env) -> None:
    """一把密钥一次加密几条：各用各的随机数、能各自解开；没授权的每条照样记审计。"""
    ops = {"atlas": ["encrypt", "decrypt"], "llm": ["decrypt"]}
    await env.create_key("atlas.credential", ops)
    texts = ["甲", "乙", "甲"]
    body = {
        "key": "atlas.credential",
        "plaintexts": [base64.b64encode(t.encode()).decode() for t in texts],
    }
    r = await env.http.post("/v1/encrypt/batch", json=body, headers=env.caller("atlas"))
    assert r.status_code == 200, r.text
    sealed = [i["ciphertext"] for i in r.json()["items"]]
    assert len(set(sealed)) == 3
    assert [_plain(await env.decrypt("atlas", ct)) for ct in sealed] == texts

    before = len(await _events())
    r = await env.http.post("/v1/encrypt/batch", json=body, headers=env.caller("llm"))
    assert r.status_code == 200
    assert [i["error"]["code"] for i in r.json()["items"]] == ["NOT_GRANTED"] * 3
    denied = (await _events())[before:]
    assert [(e.action, e.outcome) for e in denied] == [("encrypt", "denied")] * 3

    for bad in (["不是 base64"], ["eA=="] * 101):
        r = await env.http.post(
            "/v1/encrypt/batch", json=body | {"plaintexts": bad}, headers=env.caller("atlas")
        )
        assert r.status_code == 422


async def test_destroy_flow(env: Env) -> None:
    from atlas_kms.jobs import VersionDestroyJob
    from atlas_kms.keys import KeyVersion

    key = await env.create_key("mcp.upstream", {"mcp-gateway": ["encrypt", "decrypt"]})
    kid = key["id"]
    v1 = (await env.encrypt("mcp-gateway", "mcp.upstream", "token")).json()["ciphertext"]
    await env.http.post(f"/v1/keys/{kid}/rotate", headers=env.as_(env.owner))
    owner = env.as_(env.owner)

    # 只能销毁已停用的；要 Owner；要输入编码确认
    url = f"/v1/keys/{kid}/versions/1/schedule-destroy"
    r = await env.http.post(url, json={"days": 30, "confirm": "mcp.upstream"}, headers=owner)
    assert r.status_code == 409 and r.json()["code"] == "VERSION_STATE"
    await env.http.post(f"/v1/keys/{kid}/versions/1/disable", headers=owner)
    r = await env.http.post(
        url, json={"days": 30, "confirm": "mcp.upstream"}, headers=env.as_(env.writer)
    )
    assert r.status_code == 403
    r = await env.http.post(url, json={"days": 30, "confirm": "mcp"}, headers=owner)
    assert r.status_code == 422 and r.json()["code"] == "CONFIRM_MISMATCH"
    r = await env.http.post(url, json={"days": 3, "confirm": "mcp.upstream"}, headers=owner)
    assert r.status_code == 422 and r.json()["code"] == "DESTROY_DAYS"
    r = await env.http.post(url, json={"days": 7, "confirm": "mcp.upstream"}, headers=owner)
    assert r.status_code == 200
    r = await env.decrypt("mcp-gateway", v1)
    assert r.json()["details"]["state"] == "pending_destroy"

    # 撤销回已停用，再计划一次
    r = await env.http.post(f"/v1/keys/{kid}/versions/1/cancel-destroy", headers=owner)
    assert {v["version"]: v["state"] for v in r.json()["versions"]}[1] == "disabled"
    await env.http.post(url, json={"days": 7, "confirm": "mcp.upstream"}, headers=owner)

    job = VersionDestroyJob(env.app.state.kms)
    assert await job.run() == 0  # 还没到期
    async with get_sessionmaker()() as s:
        await s.execute(
            update(KeyVersion)
            .where(KeyVersion.version == 1)
            .values(destroy_after=KeyVersion.created_at)
        )
        await s.commit()
    assert await job.run() == 1
    assert await job.run() == 0

    r = await env.decrypt("mcp-gateway", v1)
    assert r.status_code == 403 and r.json()["details"]["state"] == "destroyed"
    async with get_sessionmaker()() as s:
        left = list(await s.scalars(select(KeyMaterial.version)))
    assert left == [2]  # 材料删了，版本行留着
    detail = (await env.http.get(f"/v1/keys/{kid}", headers=owner)).json()
    assert {v["version"]: v["state"] for v in detail["versions"]} == {2: "primary", 1: "destroyed"}


async def test_key_disabled_stops_everything(env: Env) -> None:
    key = await env.create_key("uc.webhook", {"usercenter": ["encrypt", "decrypt"]})
    kid = key["id"]
    ct = (await env.encrypt("usercenter", "uc.webhook", "sig")).json()["ciphertext"]
    r = await env.http.post(
        f"/v1/keys/{kid}/disable", json={"confirm": "uc.webhook"}, headers=env.as_(env.writer)
    )
    assert r.status_code == 403  # 要 Owner
    r = await env.http.post(
        f"/v1/keys/{kid}/disable", json={"confirm": "uc.webhook"}, headers=env.as_(env.owner)
    )
    assert r.status_code == 200 and r.json()["status"] == "disabled"
    for resp in (
        await env.decrypt("usercenter", ct),
        await env.encrypt("usercenter", "uc.webhook", "x"),
    ):
        assert resp.status_code == 403 and resp.json()["code"] == "KEY_DISABLED"
    await env.http.post(f"/v1/keys/{kid}/enable", headers=env.as_(env.owner))
    assert (await env.decrypt("usercenter", ct)).status_code == 200


async def test_restart_reloads_material_and_root_rewrap(env: Env, uc) -> None:  # type: ignore[no-untyped-def]
    from conftest import R1, R2, client_of, make_app

    await env.create_key("model.account", MODEL)
    ct = (await env.encrypt("model-gateway", "model.account", "k")).json()["ciphertext"]

    # 「重启」后加了新根密钥 r2（放最前）：内存里没有材料，按编号用 r1 解开
    app2 = make_app(uc, roots=f"{R2}\n{R1}")
    async with client_of(app2) as http2:
        r = await http2.post(
            "/v1/decrypt", json={"ciphertext": ct}, headers={"X-Caller-App": "llm"}
        )
        assert r.status_code == 200
        owner = Env.as_(env.owner)
        status = (await http2.get("/v1/root", headers=owner)).json()
        assert status["current"] == "r2"
        assert [(x["id"], x["materials"]) for x in status["roots"]] == [("r2", 0), ("r1", 1)]
        # 新建的密钥用 r2 包
        r = await http2.post(
            "/v1/keys",
            json={"code": "mcp.upstream", "callers": {"mcp-gateway": ["encrypt"]}},
            headers=owner,
        )
        assert r.status_code == 201
        r = await http2.post("/v1/root/rewrap", headers=Env.as_(env.writer))
        assert r.status_code == 403  # 要「全部密钥」Owner
        r = await http2.post("/v1/root/rewrap", headers=owner)
        assert r.json() == {"rewrapped": 1, "current": "r2", "remaining": 0}

    # 从 Secret 去掉 r1 再重启：照样解得开
    app3 = make_app(uc, roots=R2)
    async with client_of(app3) as http3:
        r = await http3.post(
            "/v1/decrypt", json={"ciphertext": ct}, headers={"X-Caller-App": "llm"}
        )
        assert r.status_code == 200 and _plain(r) == "k"

    # 根密钥文件里没有包它的那把：明确的 503，记审计
    app4 = make_app(uc, roots=R1.replace("r1=", "r9="))
    async with client_of(app4) as http4:
        r = await http4.post(
            "/v1/decrypt", json={"ciphertext": ct}, headers={"X-Caller-App": "llm"}
        )
        assert r.status_code == 503 and r.json()["code"] == "ROOT_KEY_MISSING"
        status = (await http4.get("/v1/root", headers=Env.as_(env.owner))).json()
        assert {"id": "r2", "current": False, "materials": 2, "missing": True} in status["roots"]
    assert (await _events())[-1].reason == "root_key_missing"


async def test_material_aad_binds_row(env: Env) -> None:
    """有人能写 KMS 的库，把 A 密钥的材料抄到 B 密钥那行：解的时候附加数据对不上。"""
    await env.create_key("a.key", {"x": ["encrypt", "decrypt"]})
    await env.create_key("b.key", {"x": ["encrypt", "decrypt"]})
    ct = (await env.encrypt("x", "b.key", "secret-b")).json()["ciphertext"]
    async with get_sessionmaker()() as s:
        rows = {r.key_uuid: r for r in await s.scalars(select(KeyMaterial))}
        a, b = list(rows.values())
        await s.execute(update(KeyMaterial).where(KeyMaterial.id == b.id).values(wrapped=a.wrapped))
        await s.commit()
    env.app.state.kms.materials._entries.clear()  # 模拟重启：内存里没有
    r = await env.decrypt("x", ct)
    assert r.status_code == 503 and r.json()["code"] == "MATERIAL_UNWRAP_FAILED"
