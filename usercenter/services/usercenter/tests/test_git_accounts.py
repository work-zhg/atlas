from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import httpx
import pytest
from atlas_base import utcnow
from atlas_usercenter.db.models import App, GitAccount, User
from atlas_usercenter.db.session import get_sessionmaker
from atlas_usercenter.gitaccounts import GitAccountFollower, GitAccountSync
from atlas_usercenter.gitaccounts.sync import BATCH, PER_CALL
from atlas_usercenter.kernel.audit import Actor
from atlas_usercenter.kernel.tenancy import platform_scope
from atlas_usercenter.provisioning.service import TenantProvisioning
from atlas_usercenter.provisioning.spec import AdminSpec
from atlas_usercenter.settings import get_settings
from sqlalchemy import insert, select, update
from uc_testkit import (
    OpsClient,
    admin_client,
    make_app,
    make_dept,
    make_tenant,
    make_user,
    root_id,
)


@dataclass
class FakeCodeRepo(httpx.AsyncBaseTransport):
    calls: list[dict[str, Any]] = field(default_factory=list)
    failing: set[str] = field(default_factory=set)
    status: int = 200
    code: str = "INTERNAL_ERROR"
    down: bool = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("连不上", request=request)
        assert request.url.path == "/internal/v1/git-accounts/sync"
        assert request.headers["x-caller-app"] == "usercenter"
        body = json.loads(request.content)
        self.calls.append({**body, "tenant": request.headers["x-tenant-id"]})
        if self.status != 200:
            return httpx.Response(self.status, json={"code": self.code, "message": "不行"})
        return httpx.Response(
            200,
            json=[
                {
                    "uid": s["uid"],
                    "outcome": "failed"
                    if s["account"] in self.failing
                    else ("ready" if s["active"] else "suspended"),
                    "reason": "Gitea 连不上" if s["account"] in self.failing else None,
                }
                for s in body["subjects"]
            ],
        )

    def told(self) -> list[tuple[str, bool]]:
        out = [(s["account"], s["active"]) for c in self.calls for s in c["subjects"]]
        self.calls.clear()
        return out


@pytest.fixture
def repo(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCodeRepo]:
    monkeypatch.setattr(get_settings(), "coderepo_url", "http://coderepo")
    yield FakeCodeRepo()


@pytest.fixture(autouse=True)
async def _apps(_clean: None) -> None:
    await make_app("代码仓库", "coderepo")
    await make_app("Atlas", "atlas")


def _sync(repo: FakeCodeRepo) -> GitAccountSync:
    return GitAccountSync(get_sessionmaker(), get_settings(), transport=repo)


async def _row(account: str) -> GitAccount:
    async with get_sessionmaker()() as session:
        with platform_scope(session):
            return (
                await session.scalars(
                    select(GitAccount)
                    .join(User, User.uuid == GitAccount.user_uuid)
                    .where(User.account == account)
                )
            ).one()


async def _due_now() -> None:
    async with get_sessionmaker()() as session:
        with platform_scope(session):
            await session.execute(
                update(GitAccount)
                .where(GitAccount.retry_at.is_not(None))
                .values(retry_at=utcnow() - timedelta(seconds=1))
            )
            await session.commit()


async def test_everyone_gets_an_account_whatever_created_them(repo: FakeCodeRepo) -> None:
    c = await admin_client()
    dept = await make_dept(c, await root_id(c), "研发中心")
    zhang, _ = await make_user(c, "zhang.ming", dept)
    r = await c.http.post(
        "/open/v1/digital-employees",
        json={"external_ref": "agent-1", "name": "制度助手", "owner_id": zhang},
        headers={"X-Caller-App": "atlas"},
    )
    bot = r.json()["account"]

    await _sync(repo).run_once()
    [call] = repo.calls
    assert call["tenant_name"] == "星海科技" and call["tenant_code"]
    assert {s["account"] for s in call["subjects"]} == {"admin", "zhang.ming", bot}
    repo.calls.clear()
    assert await _sync(repo).run_once() == 0
    assert repo.calls == []


async def test_disabling_and_enabling_are_passed_on(repo: FakeCodeRepo) -> None:
    c = await admin_client()
    dept = await make_dept(c, await root_id(c), "研发中心")
    zhang, _ = await make_user(c, "zhang.ming", dept)
    await _sync(repo).run_once()
    repo.told()

    r = await c.post(f"/api/v1/users/{zhang}/disable", {"reason": "离职"})
    assert r.status_code == 200, r.text
    await _sync(repo).run_once()
    assert repo.told() == [("zhang.ming", False)]
    assert (await _row("zhang.ming")).status == "disabled"

    r = await c.post(f"/api/v1/users/{zhang}/enable")
    assert r.status_code == 200, r.text
    await _sync(repo).run_once()
    assert repo.told() == [("zhang.ming", True)]


async def test_one_failure_waits_and_does_not_hold_up_others(repo: FakeCodeRepo) -> None:
    c = await admin_client()
    dept = await make_dept(c, await root_id(c), "研发中心")
    await make_user(c, "zhang.ming", dept)
    repo.failing.add("zhang.ming")
    await _sync(repo).run_once()
    assert (await _row("admin")).status == "active"
    row = await _row("zhang.ming")
    assert row.status is None and row.attempts == 1 and row.error == "Gitea 连不上"
    assert row.retry_at is not None and row.retry_at > utcnow()
    repo.told()

    assert await _sync(repo).run_once() == 0
    await _due_now()
    repo.failing.clear()
    await _sync(repo).run_once()
    assert repo.told() == [("zhang.ming", True)]
    row = await _row("zhang.ming")
    assert (row.status, row.attempts, row.retry_at, row.error) == ("active", 0, None, None)


@pytest.mark.parametrize("how", ["down", "rejected"])
async def test_creating_users_does_not_depend_on_the_code_repo(
    repo: FakeCodeRepo, how: str
) -> None:
    repo.down, repo.status = how == "down", 503
    c = await admin_client()
    dept = await make_dept(c, await root_id(c), "研发中心")
    await make_user(c, "zhang.ming", dept)
    await _sync(repo).run_once()
    row = await _row("zhang.ming")
    assert row.status is None and row.attempts == 1 and row.error

    repo.down, repo.status = False, 200
    await _due_now()
    await _sync(repo).run_once()
    assert (await _row("zhang.ming")).status == "active"


async def test_what_another_replica_is_doing_is_left_alone(repo: FakeCodeRepo) -> None:
    first, second = _sync(repo), _sync(repo)
    async with get_sessionmaker()() as session:
        with platform_scope(session):
            [mine] = await first._claim(session, utcnow())
        await session.commit()
    assert mine.subject.account == "admin"
    assert await second.run_once() == 0
    await _due_now()
    assert await second.run_once() == 1


async def test_a_large_backlog_goes_in_small_requests(repo: FakeCodeRepo) -> None:
    async with get_sessionmaker()() as session:
        with platform_scope(session):
            admin = (await session.scalars(select(User).where(User.account == "admin"))).one()
            session.add_all(
                User(
                    tenant_uuid=admin.tenant_uuid,
                    dept_uuid=admin.dept_uuid,
                    account=f"u{n}",
                    name=f"员工{n}",
                    status="disabled" if n == BATCH else "active",
                )
                for n in range(BATCH + 5)
            )
            await session.commit()
    assert await _sync(repo).run_once() == BATCH
    assert all(len(call["subjects"]) <= PER_CALL for call in repo.calls)
    assert repo.told()[0] == (f"u{BATCH}", False)
    assert await _sync(repo).run_once() == 6
    assert await _sync(repo).run_once() == 0


async def _open_system() -> None:
    async with get_sessionmaker()() as session:
        await TenantProvisioning(session, Actor.system(), get_settings()).open_system(
            "platform", "平台运营", AdminSpec(account="ops", name="运营", email="o@p.com")
        )
        await session.commit()


async def _switch(ops: OpsClient, tenant: str, enabled: bool) -> None:
    app = next(a for a in (await ops.get("/ops/v1/apps")).json() if a["code"] == "coderepo")
    r = await ops.put(f"/ops/v1/tenants/{tenant}/apps/{app['id']}", {"enabled": enabled})
    assert r.status_code == 200, r.text


async def test_every_company_that_can_use_the_code_repo_gets_accounts(repo: FakeCodeRepo) -> None:
    ops = OpsClient()
    await _open_system()
    await make_tenant(ops, "lanhai")
    await make_tenant(ops, "acme", blocked=("coderepo",))
    await _sync(repo).run_once()
    assert {c["tenant_code"]: len(c["subjects"]) for c in repo.calls} == {
        "default": 1,
        "platform": 1,
        "lanhai": 1,
    }
    assert len({c["tenant"] for c in repo.calls}) == 3


async def test_accounts_follow_the_companys_code_repo_switch(repo: FakeCodeRepo) -> None:
    ops = OpsClient()
    lanhai, boss = await make_tenant(ops, "lanhai")
    await _sync(repo).run_once()
    repo.told()

    await _switch(ops, lanhai, False)
    await _sync(repo).run_once()
    assert repo.told() == [("boss", False)]
    await make_user(boss, "li.gong", await root_id(boss))
    assert await _sync(repo).run_once() == 0

    await _switch(ops, lanhai, True)
    await _sync(repo).run_once()
    assert sorted(repo.told()) == [("boss", True), ("li.gong", True)]


async def test_no_accounts_until_the_code_repo_is_registered(repo: FakeCodeRepo) -> None:
    async with get_sessionmaker()() as session:
        await session.execute(update(App).where(App.code == "coderepo").values(code="other"))
        await session.commit()
    assert await _sync(repo).run_once() == 0
    assert repo.calls == []


@pytest.fixture
async def follower(repo: FakeCodeRepo) -> AsyncIterator[GitAccountFollower]:
    sync = _sync(repo)
    await sync.run_once()
    repo.told()
    follower = GitAccountFollower(sync)
    follower.start()
    yield follower
    await follower.stop()


async def _until(repo: FakeCodeRepo, accounts: int) -> list[tuple[str, bool]]:
    async with asyncio.timeout(5):
        while sum(len(c["subjects"]) for c in repo.calls) < accounts:
            await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)
    return repo.told()


async def test_a_new_user_gets_an_account_right_away(
    repo: FakeCodeRepo, follower: GitAccountFollower
) -> None:
    c = await admin_client()
    zhang, _ = await make_user(c, "zhang.ming", await root_id(c))
    assert await _until(repo, 1) == [("zhang.ming", True)]
    assert (await _row("zhang.ming")).status == "active"

    r = await c.post(f"/api/v1/users/{zhang}/disable", {"reason": "离职"})
    assert r.status_code == 200, r.text
    assert await _until(repo, 1) == [("zhang.ming", False)]
    r = await c.post(f"/api/v1/users/{zhang}/enable")
    assert r.status_code == 200, r.text
    assert await _until(repo, 1) == [("zhang.ming", True)]
    r = await c.patch(f"/api/v1/users/{zhang}", {"name": "张明"})
    assert r.status_code == 200, r.text
    await asyncio.sleep(0.05)
    assert repo.calls == []


async def test_a_new_company_gets_its_first_account_right_away(
    repo: FakeCodeRepo, follower: GitAccountFollower
) -> None:
    await make_tenant(OpsClient(), "lanhai")
    assert await _until(repo, 1) == [("boss", True)]


async def test_a_new_user_does_not_wait_behind_the_backlog(
    repo: FakeCodeRepo, follower: GitAccountFollower
) -> None:
    async with get_sessionmaker()() as session:
        with platform_scope(session):
            admin = (await session.scalars(select(User).where(User.account == "admin"))).one()
            await session.execute(
                insert(User),
                [
                    {
                        "tenant_uuid": admin.tenant_uuid,
                        "dept_uuid": admin.dept_uuid,
                        "account": f"u{n}",
                        "name": f"员工{n}",
                        "status": "active",
                    }
                    for n in range(BATCH + 5)
                ],
            )
            await session.commit()
    c = await admin_client()
    await make_user(c, "zhang.ming", await root_id(c))
    assert await _until(repo, 1) == [("zhang.ming", True)]


async def test_many_new_users_at_once_all_get_accounts(
    repo: FakeCodeRepo, follower: GitAccountFollower
) -> None:
    async with get_sessionmaker()() as session:
        with platform_scope(session):
            admin = (await session.scalars(select(User).where(User.account == "admin"))).one()
            session.add_all(
                User(
                    tenant_uuid=admin.tenant_uuid,
                    dept_uuid=admin.dept_uuid,
                    account=f"u{n}",
                    name=f"员工{n}",
                    status="active",
                )
                for n in range(BATCH + 5)
            )
            await session.commit()
    assert len(await _until(repo, BATCH + 5)) == BATCH + 5


async def test_a_user_that_was_not_saved_gets_nothing(
    repo: FakeCodeRepo, follower: GitAccountFollower
) -> None:
    async with get_sessionmaker()() as session:
        with platform_scope(session):
            admin = (await session.scalars(select(User).where(User.account == "admin"))).one()
            for account, keep in (("kept", True), ("dropped", False)):
                savepoint = await session.begin_nested()
                session.add(
                    User(
                        tenant_uuid=admin.tenant_uuid,
                        dept_uuid=admin.dept_uuid,
                        account=account,
                        name=account,
                        status="active",
                    )
                )
                await session.flush()
                await (savepoint.commit() if keep else savepoint.rollback())
            await asyncio.sleep(0.05)
            assert repo.calls == []
            await session.commit()
    assert await _until(repo, 1) == [("kept", True)]


async def test_what_could_not_be_done_at_once_is_retried(
    repo: FakeCodeRepo, follower: GitAccountFollower
) -> None:
    repo.failing.add("zhang.ming")
    c = await admin_client()
    await make_user(c, "zhang.ming", await root_id(c))
    assert await _until(repo, 1) == [("zhang.ming", True)]
    await _due_now()
    repo.failing.clear()
    await _sync(repo).run_once()
    assert repo.told() == [("zhang.ming", True)]
    assert (await _row("zhang.ming")).status == "active"


async def test_waits_quietly_while_there_is_no_platform_git(repo: FakeCodeRepo) -> None:
    repo.status, repo.code = 409, "PLATFORM_GIT_OFF"
    sync = _sync(repo)
    await sync.run_once()
    assert len(repo.calls) == 1
    row = await _row("admin")
    assert (row.attempts, row.error) == (0, None)
    await _due_now()
    assert await sync.run_once() == 0
    assert len(repo.calls) == 1


async def test_nothing_happens_without_an_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "coderepo_url", "")
    repo = FakeCodeRepo()
    assert await _sync(repo).run_once() == 0
    assert repo.calls == []
