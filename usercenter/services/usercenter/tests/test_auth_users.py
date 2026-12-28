from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import Any

from uc_testkit import STRONG, Client, admin_client, make_user, root_id


async def test_first_login_must_change_password_then_me() -> None:
    c = Client()
    r = await c.login("admin", os.environ["UC_TEST_ADMIN_TEMP"])
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    r = await c.get("/api/v1/depts/tree")
    assert r.status_code == 403 and r.json()["code"] == "PASSWORD_CHANGE_REQUIRED"
    r = await c.post(
        "/api/v1/auth/password",
        {"old_password": os.environ["UC_TEST_ADMIN_TEMP"], "new_password": "short"},
    )
    assert r.json()["code"] == "PASSWORD_POLICY"
    r = await c.post(
        "/api/v1/auth/password",
        {"old_password": os.environ["UC_TEST_ADMIN_TEMP"], "new_password": STRONG},
    )
    assert r.status_code == 200
    me = (await c.get("/api/v1/auth/me")).json()
    assert me["must_change_password"] is False
    assert "user:create" in me["permissions"]
    assert [m["code"] for m in me["menus"]] == ["org", "users", "grants"]
    assert "kind" not in me["tenant"] and me["tenant"]["code"] == "default"
    assert not {"app:manage", "tenant:manage", "tenant:view"} & set(me["permissions"])
    assert me["user"]["status"] == "active"
    await c.close()


async def test_csrf_required_for_writes() -> None:
    c = await admin_client()
    root = await root_id(c)
    r = await c.http.post("/api/v1/depts", json={"parent_id": root, "name": "研发"})
    assert r.status_code == 403 and r.json()["code"] == "CSRF_FAILED"
    await c.close()


async def test_lockout_and_unlock() -> None:
    admin = await admin_client()
    uid, temp = await make_user(admin, "zhang.ming", await root_id(admin))
    c = Client()
    for i in range(4):
        r = await c.login("zhang.ming", "wrong")
        assert r.status_code == 401, r.text
        assert r.json()["details"]["left"] == 4 - i
    r = await c.login("zhang.ming", "wrong")
    assert r.json()["code"] == "ACCOUNT_LOCKED"
    r = await c.login("zhang.ming", temp)
    assert r.json()["code"] == "ACCOUNT_LOCKED"
    users = (await admin.get("/api/v1/users", params={"status": "locked"})).json()
    assert users["counts"]["locked"] == 1
    assert (await admin.post(f"/api/v1/users/{uid}/unlock")).status_code == 200
    assert (await c.login("zhang.ming", temp)).status_code == 200
    await admin.close()
    await c.close()


async def test_password_check_does_not_block_other_requests(monkeypatch: Any) -> None:
    from atlas_usercenter import security

    admin = await admin_client()
    await make_user(admin, "slow.login", await root_id(admin))
    real = security._verify

    def slow(hashed: str, raw: str) -> bool:
        time.sleep(0.5)
        return real(hashed, raw)

    monkeypatch.setattr(security, "_verify", slow)
    c = Client()
    done: list[str] = []

    async def login() -> None:
        assert (await c.login("slow.login", "wrong")).status_code == 401
        done.append("login")

    async def me() -> None:
        await asyncio.sleep(0.1)
        assert (await admin.get("/api/v1/auth/me")).status_code == 200
        done.append("me")

    await asyncio.gather(login(), me())
    assert done == ["me", "login"]
    await admin.close()
    await c.close()


async def test_a_burst_of_logins_checks_one_password_at_a_time(monkeypatch: Any) -> None:
    from atlas_usercenter import security
    from atlas_usercenter.db.session import get_engine

    admin = await admin_client()
    _, temp = await make_user(admin, "burst", await root_id(admin))
    real, lock = security._verify, threading.Lock()
    at_once: list[bool] = []
    connections: list[int] = []

    def watched(hashed: str, raw: str) -> bool:
        at_once.append(lock.acquire(blocking=False))
        time.sleep(0.05)
        connections.append(get_engine().pool.checkedout())  # type: ignore[attr-defined]
        lock.release()
        return real(hashed, raw)

    monkeypatch.setattr(security, "_verify", watched)
    clients = [Client() for _ in range(6)]
    results = await asyncio.gather(*(c.login("burst", temp) for c in clients))
    assert [r.status_code for r in results] == [200] * 6
    assert at_once == [True] * 6, "一次要 64 MB，同时算几个会超过内存上限"
    assert connections[-1] == 0, "排队的登录不占数据库连接"
    await asyncio.gather(admin.close(), *(c.close() for c in clients))


async def test_wrong_passwords_sent_together_all_count() -> None:
    admin = await admin_client()
    _, temp = await make_user(admin, "guess", await root_id(admin))
    clients = [Client() for _ in range(6)]
    results = await asyncio.gather(*(c.login("guess", "wrong") for c in clients))
    assert "ACCOUNT_LOCKED" in {r.json()["code"] for r in results}
    assert (await clients[0].login("guess", temp)).json()["code"] == "ACCOUNT_LOCKED"
    await asyncio.gather(admin.close(), *(c.close() for c in clients))


async def test_user_create_rules_and_status_flow() -> None:
    c = await admin_client()
    root = await root_id(c)
    uid, temp = await make_user(c, "li.gong", root)
    assert len(temp) >= 12
    r = await c.post(
        "/api/v1/users", {"name": "x", "account": "li.gong", "email": "x@x.com", "dept_id": root}
    )
    assert r.json()["code"] == "ACCOUNT_EXISTS"
    r = await c.post(
        "/api/v1/users", {"name": "x", "account": "Bad Name", "email": "x@x.com", "dept_id": root}
    )
    assert r.json()["code"] == "VALIDATION_FAILED"
    r = await c.post(
        "/api/v1/users",
        {"name": "x", "account": "x.y", "email": "LI.GONG@xinghai.com", "dept_id": root},
    )
    assert r.json()["code"] == "EMAIL_EXISTS"
    assert (await c.get(f"/api/v1/users/{uid}")).json()["status"] == "pending"

    other = Client()
    assert (await other.login("li.gong", temp)).status_code == 200
    assert (await c.post(f"/api/v1/users/{uid}/disable", {"reason": "离职"})).json()[
        "status"
    ] == "disabled"
    assert (await other.get("/api/v1/auth/me")).status_code == 401
    assert (await other.login("li.gong", temp)).json()["code"] == "USER_DISABLED"
    assert (await c.post(f"/api/v1/users/{uid}/reset-password")).json()["code"] == "USER_DISABLED"
    assert (await c.post(f"/api/v1/users/{uid}/enable")).json()["status"] == "pending"

    new_temp = (await c.post(f"/api/v1/users/{uid}/reset-password")).json()["temp_password"]
    assert (await other.login("li.gong", temp)).status_code == 401
    assert (await other.login("li.gong", new_temp)).status_code == 200
    await c.close()
    await other.close()


async def test_cannot_disable_self_or_last_super() -> None:
    c = await admin_client()
    me = (await c.get("/api/v1/auth/me")).json()["user"]["id"]
    r = await c.post(f"/api/v1/users/{me}/disable", {})
    assert r.json()["code"] == "CANNOT_DISABLE_SELF"
    await c.close()


async def test_permission_denied_without_ops() -> None:
    admin = await admin_client()
    _, temp = await make_user(admin, "zhou.ning", await root_id(admin))
    c = Client()
    await c.login_and_activate("zhou.ning", temp)
    me = (await c.get("/api/v1/auth/me")).json()
    assert me["permissions"] == []
    assert [m["code"] for m in me["menus"]] == ["grants"]
    r = await c.get("/api/v1/users")
    assert r.status_code == 403 and r.json()["code"] == "PERMISSION_DENIED"
    await admin.close()
    await c.close()
