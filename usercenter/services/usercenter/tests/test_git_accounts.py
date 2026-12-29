from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_base import utcnow
from atlas_usercenter.db.models import GitAccount, User
from atlas_usercenter.db.session import get_sessionmaker
from atlas_usercenter.gitaccounts import GitAccountSync
from atlas_usercenter.gitaccounts.sync import BATCH, PER_CALL
from atlas_usercenter.kernel.tenancy import platform_scope
from atlas_usercenter.settings import get_settings
from sqlalchemy import select, update
from uc_testkit import (
    OpsClient,
    admin_client,
    make_app,
    make_dept,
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
    await make_app("Atlas", "atlas")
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


async def test_companies_are_asked_for_separately_and_operators_are_skipped(
    repo: FakeCodeRepo,
) -> None:
    ops = OpsClient()
    other = UUID("00000000-0000-7000-8000-0000000000b2")
    r = await ops.post(
        "/ops/v1/tenants",
        {
            "uuid": str(other),
            "code": "lanhai",
            "name": "蓝海集团",
            "admin": {"account": "admin", "name": "蓝海管理员", "email": "a@lanhai.com"},
        },
    )
    assert r.status_code in (200, 201), r.text
    await _sync(repo).run_once()
    assert {c["tenant_code"]: len(c["subjects"]) for c in repo.calls}["lanhai"] == 1
    assert len({c["tenant"] for c in repo.calls}) == 2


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
