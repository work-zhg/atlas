from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from uuid import uuid4

import httpx
import pytest
from atlas_skill.access.usercenter import UserCenterGateway
from atlas_skill.api.app import create_app
from skill_testkit import OTHER_TENANT, TEST_TENANT

_IN_TENANT = {"status": "active", "tenant_id": TEST_TENANT}
SNAPSHOTS = {
    "u-reviewer": {"can_access": True, "permissions": ["skill:review"], "user": _IN_TENANT},
    "u-member": {"can_access": True, "permissions": ["chat:use"], "user": _IN_TENANT},
    "u-outsider": {"can_access": False, "permissions": [], "user": _IN_TENANT},
}


@pytest.fixture
def uc_mode() -> Iterator[list[dict[str, str | None]]]:
    calls: list[dict[str, str | None]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert "authorization" not in req.headers
        assert req.headers["x-caller-app"] == "skill"
        uid = req.url.path.split("/")[4]
        calls.append({"auth_uid": uid, "x-tenant-id": req.headers.get("x-tenant-id")})
        body = SNAPSHOTS.get(uid)
        return httpx.Response(200, json=body) if body else httpx.Response(404, json={})

    _handlers.append(handler)
    yield calls
    _handlers.clear()


_handlers: list[object] = []


@pytest.fixture
async def client(storage, uc_mode) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    uc = UserCenterGateway("http://uc", transport=httpx.MockTransport(_handlers[-1]))  # type: ignore[arg-type]
    app = create_app(storage=storage, uc=uc)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://skill",
        headers={"X-Tenant-Id": TEST_TENANT},
    ) as c:
        yield c


async def test_uc_identity_headers_and_operations(
    client: httpx.AsyncClient, uc_mode: list[dict[str, str | None]]
) -> None:
    assert (await client.get("/api/v1/skills")).status_code == 401
    r = await client.get("/api/v1/skills", headers={"X-User-Id": "u-reviewer"})
    assert r.status_code == 401
    assert (await client.get("/api/v1/skills", headers={"X-Uid": "ghost"})).status_code == 401
    r = await client.get("/api/v1/skills", headers={"X-Uid": "u-outsider"})
    assert r.status_code == 403

    reviewer = {"X-Uid": "u-reviewer"}
    assert (await client.get("/api/v1/skills", headers=reviewer)).status_code == 200
    assert uc_mode[-1] == {"auth_uid": "u-reviewer", "x-tenant-id": TEST_TENANT}
    member = {"X-Uid": "u-member"}
    assert (await client.get("/api/v1/skills", headers=member)).status_code == 200
    assert (await client.get("/api/v1/audit", headers=member)).status_code == 403
    r = await client.post(f"/api/v1/skill-uploads/{uuid4()}/approve", json={}, headers=member)
    assert r.status_code == 403

    me = (await client.get("/api/v1/me", headers=member)).json()
    assert me == {"uid": "u-member", "can_upload": False, "can_review": False, "can_audit": False}
    me = (await client.get("/api/v1/me", headers=reviewer)).json()
    assert (me["can_upload"], me["can_review"], me["can_audit"]) == (True, True, False)

    on_behalf = {"X-Uid": "u-member", "X-Auth-Uid": "u-reviewer"}
    me = (await client.get("/api/v1/me", headers=on_behalf)).json()
    assert (me["uid"], me["can_review"]) == ("u-member", True)

    r = await client.post(
        f"/api/v1/skill-uploads/{uuid4()}/approve", json={"note": "ok"}, headers=reviewer
    )
    assert r.status_code == 404, r.text

    assert sum(1 for c in uc_mode if c["auth_uid"] == "u-reviewer") == 1


async def test_tenant_header_is_checked_against_user_center(client: httpx.AsyncClient) -> None:
    bare = httpx.AsyncClient(transport=client._transport, base_url="http://skill")
    async with bare:
        r = await bare.get("/api/v1/skills", headers={"X-Uid": "u-member"})
        assert r.status_code == 401 and "X-Tenant-Id" in r.json()["message"]
    elsewhere = {"X-Uid": "u-member", "X-Tenant-Id": OTHER_TENANT}
    r = await client.get("/api/v1/skills", headers=elsewhere)
    assert r.status_code == 401 and "不一致" in r.json()["message"]
