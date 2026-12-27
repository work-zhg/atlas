from __future__ import annotations

import pytest
from atlas_message.errors import Conflict
from conftest import ADMIN, OTHER_TENANT, UID, World


async def test_channels_describe_what_to_fill(world: World) -> None:
    r = await world.http.get("/v1/options", headers=world.as_person(ADMIN))
    ding, group, wecom, feishu = r.json()["channels"]
    assert (ding["code"], ding["kind"]) == ("dingtalk", "app")
    assert [(f["code"], f["secret"], f["required"]) for f in ding["fields"]] == [
        ("client_id", False, True),
        ("client_secret", True, True),
    ]
    assert ding["steps"]
    assert {c["kind"] for c in (group, wecom, feishu)} == {"group"}
    assert [(f["code"], f["required"]) for f in group["fields"]] == [
        ("url", True),
        ("secret", False),
    ]
    r = await world.http.get("/v1/channels", headers=world.as_system())
    assert r.json()[0] == {"code": "dingtalk", "name": "钉钉", "kind": "app"}


async def test_only_managers_create_change_and_delete(world: World) -> None:
    credential = {"client_id": "demo_app", "client_secret": "demo_secret"}
    assert (await world.create_bot("dingtalk", credential, uid=UID)).status_code == 403
    body = {"system": "crm", "channel": "dingtalk", "name": "a", "credential": credential}
    r = await world.http.post("/v1/bots", headers=world.as_system(), json=body)
    assert (r.status_code, r.json()["code"]) == (403, "MANAGER_ONLY")
    r = await world.create_bot("dingtalk", credential, code="stranger")
    assert (r.status_code, r.json()["code"]) == (422, "SYSTEM_UNKNOWN")
    bot = await world.add_bot()
    for who in (world.as_system(), world.as_person()):
        url = f"/v1/bots/{bot}"
        change = {"name": "b", "options": {}}
        assert (await world.http.put(url, headers=who, json=change)).status_code == 403
        assert (await world.http.delete(url, headers=who)).status_code == 403
    admin = world.as_person(ADMIN)
    r = await world.http.put(f"/v1/bots/{bot}", headers=admin, json={"name": " 新名称 "})
    assert r.json()["name"] == "新名称"
    r = await world.http.put(f"/v1/bots/{bot}", headers=admin, json={"name": " "})
    assert r.json()["code"] == "BOT_NAME_REQUIRED"
    assert (await world.http.delete(f"/v1/bots/{bot}", headers=admin)).status_code == 204
    assert world.rows("msg_bot") == []


async def test_systems_select_from_their_own_usable_bots(world: World) -> None:
    bot = await world.add_bot()

    async def found(code: str = "crm", **query: str) -> list[str]:
        r = await world.http.get(
            "/v1/bots/selectable", headers=world.as_system(code=code), params=query
        )
        assert r.status_code == 200, r.text
        assert r.json()["total"] == len(r.json()["items"])
        return [b["id"] for b in r.json()["items"]]

    assert await found() == await found(q="报销", channel="dingtalk") == [bot]
    assert await found(code="hr") == await found(q="别的") == await found(kind="group") == []
    await world.http.post(f"/v1/bots/{bot}/disable", headers=world.as_person(ADMIN))
    assert await found() == []
    r = await world.http.get("/v1/bots/selectable", headers=world.as_person(ADMIN))
    assert r.status_code == 403


async def test_create_stores_only_ciphertext(world: World) -> None:
    bot = await world.add_bot()
    [row] = world.rows("msg_bot")
    assert str(row["bot_uuid"]) == bot
    assert row["owner_system"] == "crm"
    assert "demo_secret" not in str(row)
    r = await world.http.post("/v1/bots/batch", headers=world.as_system(), json={"ids": [bot]})
    assert r.json()[0]["status"] == "ready"
    assert "demo_secret" not in r.text


async def test_create_rejects_wrong_or_missing_credential(world: World) -> None:
    async def create(credential: dict[str, str]) -> tuple[int, str]:
        r = await world.create_bot("dingtalk", credential)
        assert "demo_wrong" not in r.text
        return r.status_code, r.json()["code"]

    wrong = {"client_id": "demo_app", "client_secret": "demo_wrong"}
    assert await create(wrong) == (422, "CREDENTIAL_REJECTED")
    assert await create({"client_id": "demo_app"}) == (422, "CREDENTIAL_FIELD_REQUIRED")
    world.ding.down = True
    assert await create(wrong) == (503, "CHANNEL_UNAVAILABLE")
    assert world.rows("msg_bot") == []


async def test_one_bot_is_created_once_even_across_tenants(world: World) -> None:
    await world.add_bot()
    credential = {"client_id": "demo_app", "client_secret": "demo_secret"}
    r = await world.create_bot("dingtalk", credential, code="hr")
    assert (r.status_code, r.json()["code"]) == (409, "BOT_EXISTS")
    with pytest.raises(Conflict):
        await world.add_elsewhere()


async def test_other_systems_and_tenants_cannot_see_it(world: World) -> None:
    bot = await world.add_bot()
    for who in (world.as_system(code="hr"), world.as_system(OTHER_TENANT)):
        r = await world.http.post("/v1/bots/batch", headers=who, json={"ids": [bot]})
        assert r.json() == []


async def test_people_and_unknown_systems_cannot_call_system_api(world: World) -> None:
    for who in (world.as_person(), world.as_system(code="stranger"), {}):
        r = await world.http.get("/v1/channels", headers=who)
        assert (r.status_code, r.json()["code"]) == (403, "SYSTEM_ONLY")


async def test_replace_credential(world: World) -> None:
    bot = await world.add_bot()

    async def replace(client_id: str, secret: str) -> tuple[int, str | None]:
        r = await world.http.post(
            f"/v1/bots/{bot}/credential",
            headers=world.as_person(ADMIN),
            json={"credential": {"client_id": client_id, "client_secret": secret}},
        )
        return r.status_code, r.json()["code"] if r.content else None

    before = world.rows("msg_bot")[0]["credential_kms"]
    assert await replace("demo_other", "demo_secret2") == (422, "CREDENTIAL_OTHER_BOT")
    assert await replace("demo_app", "demo_wrong") == (422, "CREDENTIAL_REJECTED")
    assert world.rows("msg_bot")[0]["credential_kms"] == before
    world.ding.apps["demo_app"] = "demo_new"
    assert await replace("demo_app", "demo_new") == (204, None)
    assert world.rows("msg_bot")[0]["credential_kms"] != before


async def test_manager_disables_and_owner_system_is_told(world: World) -> None:
    bot = await world.add_bot()
    url = f"/v1/bots/{bot}"
    assert (await world.http.post(f"{url}/disable", headers=world.as_person())).status_code == 403
    admin = world.as_person(ADMIN)
    page = (await world.http.get("/v1/bots", headers=admin)).json()
    assert (page["total"], page["items"][0]["system_name"]) == (1, "客户系统")

    assert (await world.http.post(f"{url}/disable", headers=admin)).json()["status"] == "disabled"
    assert (await world.http.post(f"{url}/enable", headers=admin)).json()["status"] == "ready"
    await world.settle()
    assert [b["status"] for b in world.system.bodies("bot_state")] == ["disabled", "ready"]
    assert {b["bot_id"] for b in world.system.bodies("bot_state")} == {bot}


async def test_me(world: World) -> None:
    r = await world.http.get("/v1/me", headers=world.as_person(ADMIN))
    assert r.json() == {"uid": ADMIN, "name": "管理员", "manager": True}
    r = await world.http.get("/v1/me", headers=world.as_person(UID))
    assert r.json()["manager"] is False
    assert (await world.http.get("/v1/me")).status_code == 401
