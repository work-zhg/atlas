from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
from atlas_skill.access.usercenter import UserCenterGateway
from atlas_skill.api.app import create_app
from atlas_skill.db.session import get_engine
from skill_testkit import TEST_TENANT, FakeModel, make_zip, skill_files
from sqlalchemy import event

SECRET = {"scripts/a.py": b'TOKEN = "demo_abcdef123"\n'}
ALICE, CAROL, DAVE, BOSS = (f"00000000-0000-0000-0000-0000000000{n}" for n in (11, 12, 13, 14))
NAMES = {ALICE: "林晓", CAROL: "陈默", BOSS: "周宁"}
ROLES: dict[str, list[str]] = {ALICE: ["skill:upload"], CAROL: ["skill:upload"], DAVE: []}


class Caller:
    def __init__(self, client: httpx.AsyncClient, settle: Callable[[], Any]) -> None:
        self.http, self._settle = client, settle

    async def call(
        self, method: str, path: str, body: Any = None, *, as_: str = ALICE
    ) -> httpx.Response:
        return await self.http.request(method, f"/api/v1{path}", json=body, headers={"X-Uid": as_})

    async def upload(
        self, files: dict[str, bytes], *, as_: str = ALICE, **form: str
    ) -> httpx.Response:
        made = await self.http.post(
            "/api/v1/skills",
            files={"file": ("skill.zip", make_zip(files), "application/zip")},
            data=form,
            headers={"X-Uid": as_},
        )
        await self._settle()
        return made

    async def draft(self, slug: str = "demo", *, as_: str = ALICE) -> dict[str, Any]:
        found = await self.call("GET", f"/skills/{slug}/draft", as_=as_)
        assert found.status_code == 200, found.text
        return found.json()  # type: ignore[no-any-return]

    async def act(
        self, what: str, body: Any = None, *, as_: str = ALICE, slug: str = "demo"
    ) -> httpx.Response:
        done = await self.call("POST", f"/skills/{slug}/draft/{what}", body, as_=as_)
        await self._settle()
        return done

    async def release(self, files: dict[str, bytes], slug: str = "demo") -> dict[str, Any]:
        assert (await self.upload(files)).status_code == 201
        done = await self.act("publish", slug=slug)
        assert done.status_code == 200, done.text
        return done.json()  # type: ignore[no-any-return]


@pytest.fixture
def uc() -> UserCenterGateway:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/users/batch"):
            ids = json.loads(request.content)["ids"]
            known = [{"id": i, "name": NAMES[i], "account": i} for i in ids if i in NAMES]
            return httpx.Response(200, json=known)
        uid = request.url.path.split("/")[4]
        allowed = ROLES.get(uid, ["skill:upload", "skill:review", "audit:view"])
        user = {"status": "active", "tenant_id": TEST_TENANT}
        return httpx.Response(200, json={"can_access": True, "permissions": allowed, "user": user})

    return UserCenterGateway("http://uc.invalid", transport=httpx.MockTransport(handler))


@pytest.fixture
async def api(storage, uc, model) -> AsyncIterator[Caller]:  # type: ignore[no-untyped-def]
    import asyncio

    app = create_app(storage=storage, uc=uc, model=model)

    async def settle() -> None:
        while app.state.check_runner._running:
            await asyncio.sleep(0.005)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://skill",
        headers={"X-Uid": BOSS, "X-Tenant-Id": TEST_TENANT},
    ) as client:
        yield Caller(client, settle)


async def test_upload_check_publish_and_runtime_view(api: Caller) -> None:
    made = await api.upload(skill_files())
    assert made.status_code == 201, made.text
    assert made.json()["stage"] == "checking"
    draft = await api.draft()
    assert (draft["stage"], draft["checked"], draft["to_check"]) == ("ready", 1, 1)
    assert draft["people"] == {ALICE: "林晓"}
    done = await api.act("publish")
    assert (done.json()["version"], done.json()["status"]) == (1, "published")
    assert (await api.call("GET", "/skills/demo/draft")).status_code == 404

    version = (await api.http.get("/internal/skills/demo/versions/1")).json()
    assert version["description"].startswith("演示技能")
    assert version["files"][0]["path"] == "SKILL.md"
    catalog = (await api.http.get("/internal/skills/catalog")).json()
    assert [(c["slug"], c["latest"]) for c in catalog] == [("demo", 1)]
    text = await api.call("GET", "/skills/demo/versions/1/files/SKILL.md", as_=DAVE)
    assert text.status_code == 200 and text.text.startswith("---")


async def test_fix_a_risk_and_publish(api: Caller) -> None:
    await api.upload(skill_files(extra=SECRET))
    [risk] = (await api.draft())["check"]["risks"]
    assert (risk["item"], risk["path"], risk["line"]) == ("secret", "scripts/a.py", 1)
    assert "demo_abcdef123" not in json.dumps(risk) and risk["fix"]
    refused = await api.act("publish")
    assert refused.status_code == 409
    fix = {"fixes": [{"path": risk["path"], "id": risk["id"]}]}
    assert (await api.act("fixes", fix)).json()["stage"] == "checking"
    assert (await api.draft())["stage"] == "ready"
    file = await api.call("GET", "/skills/demo/draft/files/scripts/a.py")
    assert 'os.environ["TOKEN"]' in file.text
    edited = await api.call("PUT", "/skills/demo/draft/files/scripts/a.py", {"text": "print(1)\n"})
    assert edited.status_code == 200


async def test_approval_goes_through_a_manager(api: Caller) -> None:
    await api.upload(skill_files(extra=SECRET))
    assert (await api.act("submit", {"reason": ""})).status_code == 422
    assert (await api.act("submit", {"reason": "内网使用"})).json()["stage"] == "in_review"
    assert (await api.act("approve")).status_code == 403
    assert (await api.act("reject", {"reason": "x"}, as_=CAROL)).status_code == 403
    assert (await api.call("GET", "/skills/demo/draft", as_=CAROL)).status_code == 404
    seen = await api.draft(as_=BOSS)
    assert (seen["mine"], seen["reason"]) == (False, "内网使用")

    assert (await api.act("reject", {"reason": "换成环境变量"}, as_=BOSS)).status_code == 204
    back = await api.draft()
    assert (back["stage"], back["review_note"]) == ("risky", "换成环境变量")
    assert back["people"] == {ALICE: "林晓", BOSS: "周宁"}
    await api.act("submit", {"reason": "确实需要"})
    assert (await api.act("approve", as_=BOSS)).status_code == 204
    ready = await api.draft()
    assert (ready["stage"], len(ready["check"]["approved"])) == ("ready", 1)
    assert (await api.act("publish", as_=BOSS)).status_code == 409
    published = (await api.act("publish")).json()
    assert published["reviewed_by"] == BOSS
    assert [f["item"] for f in published["check"]["approved"]] == ["secret"]


async def test_someone_elses_draft_names_them(api: Caller) -> None:
    await api.release(skill_files())
    await api.upload(skill_files(body="第二版\n"))
    taken = await api.upload(skill_files(body="我也改\n"), as_=CAROL)
    assert taken.status_code == 409 and taken.json()["message"].startswith("林晓 正在修改")
    assert (await api.call("DELETE", "/skills/demo/draft", as_=CAROL)).status_code == 404
    assert (await api.call("DELETE", "/skills/demo/draft", as_=BOSS)).status_code == 204
    assert (await api.upload(skill_files(body="我也改\n"), as_=CAROL)).status_code == 201


async def test_improve_a_published_description(api: Caller) -> None:
    await api.release(skill_files())
    source = (await api.call("GET", "/skills/demo/description")).json()
    assert (source["draft"], source["editable"]) == (False, True)
    text = {"text": "查询销售数据。用户问卖了多少时使用。"}
    assert (await api.call("PUT", "/skills/demo/description", text, as_=DAVE)).status_code == 403
    made = (await api.call("PUT", "/skills/demo/description", text)).json()
    assert (made["origin"], made["in_use"], made["description"]) == (
        "description",
        1,
        text["text"],
    )
    source = (await api.call("GET", "/skills/demo/description")).json()
    assert (source["draft"], source["description"]) == (True, text["text"])


async def test_the_list_carries_drafts_and_names(api: Caller) -> None:
    await api.release(skill_files())
    await api.upload(skill_files(extra=SECRET))
    listed = (await api.call("GET", "/skills")).json()
    [skill] = listed["skills"]
    assert (skill["latest"]["version"], skill["draft"]["stage"]) == (1, "risky")
    assert listed["people"] == {ALICE: "林晓"}
    [skill] = (await api.call("GET", "/skills", as_=DAVE)).json()["skills"]
    assert skill["draft"] is None and not skill["editable"]


async def test_only_uploaders_may_upload(api: Caller) -> None:
    assert (await api.upload(skill_files(), as_=DAVE)).status_code == 403


async def test_blocked_upload_returns_hits(api: Caller) -> None:
    resp = await api.upload({"README.md": b"no skill"})
    assert resp.status_code == 400
    found = resp.json()["details"]
    assert found["layer"] == "structure"
    assert any("SKILL.md" in h for h in found["hits"])


async def test_updating_a_skill_takes_only_its_own_package(api: Caller) -> None:
    await api.release(skill_files())
    wrong = await api.upload(skill_files(name="other"), slug="demo")
    assert wrong.status_code == 400 and "other" in wrong.json()["message"]


async def test_versions_batch(api: Caller) -> None:
    for name in ("demo", "one", "two", "three"):
        await api.release(skill_files(name=name), name)
    await api.upload(skill_files(name="draft"))

    async def cost(slugs: list[str]) -> tuple[int, list[str]]:
        seen: list[str] = []

        def count(_c: object, _cur: object, statement: str, *_: object) -> None:
            seen.append(statement)

        engine = get_engine().sync_engine
        event.listen(engine, "before_cursor_execute", count)
        try:
            refs = [{"slug": s, "version": 1} for s in slugs]
            resp = await api.http.post("/internal/skills/versions/batch", json={"refs": refs})
        finally:
            event.remove(engine, "before_cursor_execute", count)
        assert resp.status_code == 200, resp.text
        return len(seen), [r["slug"] for r in resp.json()]

    few, one = await cost(["demo"])
    many, rest = await cost(["demo", "one", "two", "three", "draft", "nope"])
    assert one == ["demo"] and rest == ["demo", "one", "three", "two"]
    assert many == few
    single = (await api.http.get("/internal/skills/one/versions/1")).json()
    refs = {"refs": [{"slug": "one", "version": 1}]}
    assert (await api.http.post("/internal/skills/versions/batch", json=refs)).json() == [single]


async def test_listing_costs_the_same_however_many_drafts(api: Caller) -> None:
    async def cost() -> int:
        seen: list[str] = []

        def count(_c: object, _cur: object, statement: str, *_: object) -> None:
            seen.append(statement)

        engine = get_engine().sync_engine
        event.listen(engine, "before_cursor_execute", count)
        try:
            assert (await api.call("GET", "/skills")).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", count)
        return len(seen)

    await api.upload(skill_files(extra=SECRET))
    few = await cost()
    for name in ("one", "two", "three"):
        await api.upload(skill_files(name=name, extra=SECRET))
    assert await cost() == few


async def test_status_actions(api: Caller) -> None:
    await api.release(skill_files())
    revoke = "/skills/demo/versions/1/revoke"
    assert (await api.call("POST", revoke, {"reason": "x"})).status_code == 403
    assert (await api.call("POST", revoke, {}, as_=BOSS)).status_code == 400
    resp = await api.call("POST", revoke, {"reason": "泄露"}, as_=BOSS)
    assert resp.json()["status"] == "revoked"
    assert (await api.http.get("/internal/skills/revoked")).json()[0]["reason"] == "泄露"
    again = await api.call("POST", "/skills/demo/versions/1/enable", as_=BOSS)
    assert again.status_code == 409


async def test_internal_needs_no_token(api: Caller) -> None:
    ok = await api.http.get("/internal/skills/catalog", headers={"X-Caller-App": "atlas"})
    assert ok.status_code == 200
    bare = httpx.AsyncClient(transport=api.http._transport, base_url="http://skill")
    async with bare:
        assert (await bare.get("/internal/skills/catalog")).status_code == 401


async def test_audit_records_writes(api: Caller) -> None:
    await api.release(skill_files())
    found = (await api.call("GET", "/audit?target_id=demo", as_=BOSS)).json()
    assert {a["action"] for a in found} == {"skill.upload", "skill.publish"}


async def test_old_check_records_read_as_empty(api: Caller, model: FakeModel) -> None:
    from atlas_skill.schemas import CheckOut

    old = {"content": {"result": "warn", "hits": ["x"]}, "history": []}
    assert CheckOut.model_validate(old) == CheckOut()
