from __future__ import annotations

import httpx
import pytest
from atlas_knowledge.access.perms import DATA_CODE, Grant
from atlas_knowledge.access.usercenter import UserCenterGateway
from atlas_knowledge.errors import Conflict, Forbidden
from atlas_usercenter.api.app import create_app
from uc_testkit import OpsClient, admin_client, make_app, make_user, root_id


async def test_uc_data_permissions_adapter() -> None:
    c = await admin_client()
    root = await root_id(c)
    li, _ = await make_user(c, "li.gong", root)
    he, _ = await make_user(c, "he.chao", root)
    app_id = (await make_app("Atlas", "atlas"))["app"]["id"]
    ops = OpsClient()
    dt = (
        await ops.post(f"/ops/v1/apps/{app_id}/data-types", {"code": DATA_CODE, "name": "知识库"})
    ).json()
    await ops.close()

    perms = UserCenterGateway("http://uc", transport=httpx.ASGITransport(app=create_app()))

    async def level(user: str, dataset: str) -> str:
        return (await perms.levels(user, [dataset]))[dataset]

    try:
        await perms.create(
            "kb1", "制度库", [Grant("OWNER", "user", li), Grant("READ", "dept", root, True)]
        )
        assert await level(li, "kb1") == "OWNER"
        assert await level(he, "kb1") == "READ"
        ids, type_level = await perms.accessible(he, "READ")
        assert ids == {"kb1": "READ"} and type_level == "NONE"

        with pytest.raises(Forbidden):
            await perms.grant("kb1", he, [Grant("WRITE", "user", he)])
        await perms.grant("kb1", li, [Grant("WRITE", "user", he)])
        assert await level(he, "kb1") == "WRITE"
        acl = await perms.acl("kb1")
        he_row = next(a for a in acl if a["subject"].get("id") == he)
        owner_row = next(a for a in acl if a["permission"] == "OWNER")
        await perms.update(he_row["id"], li, level="READ", include_sub=None)
        assert await level(he, "kb1") == "READ"
        with pytest.raises(Conflict):
            await perms.revoke(owner_row["id"], li)
        await perms.revoke(he_row["id"], li)

        r = await c.post(
            f"/api/v1/data-types/{dt['id']}/acl",
            {"level": "OWNER", "subjects": [{"type": "user", "id": he}]},
        )
        assert r.status_code == 201, r.text
        assert await level(he, "kb1") == "OWNER"
        assert await perms.levels(he, ["kb1", "never-registered"]) == {
            "kb1": "OWNER",
            "never-registered": "OWNER",
        }
        _, type_level = await perms.accessible(he, "READ")
        assert type_level == "OWNER"

        await perms.rename("kb1", "制度库（新）")
        await perms.cleanup("kb1")
        assert await perms.acl("kb1") == []
        assert await level(li, "kb1") == "NONE"
    finally:
        await perms.aclose()
        await c.close()
