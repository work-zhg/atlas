from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from conftest import Env
from fakes import OTHER_TENANT, TENANT
from fastapi import FastAPI
from test_platform import ADMIN_TOKEN
from test_repos import FakeRepos, Repo

HOST = "gitea.company.local"
READERS = {"id": 7, "name": "readers", "permission": "none", "units_map": {"repo.code": "read"}}
WHO = {"name": "同事", "email": "mate@company.com"}


@dataclass
class Company(FakeRepos):
    owners: dict[str, list[str]] = field(default_factory=dict)
    open: set[str] = field(default_factory=set)
    readers: list[str] = field(default_factory=list)

    def shown(self, repo: Repo, login: str | None = None) -> dict[str, Any]:
        mine = login in self.owners.get(repo.path.split("/")[0], [])
        admin = mine or repo.people.get(login or "") == "admin"
        return {
            **repo.out(),
            "private": repo.path not in self.open,
            "owner": {"login": repo.path.split("/")[0]},
            "permissions": {"admin": admin},
        }

    def app(self) -> FastAPI:
        app = FastAPI()
        gt = self

        @app.get("/api/v1/version")
        async def version() -> Any:
            return {"version": "1.26.0"}

        @app.get("/api/v1/user")
        async def me() -> Any:
            return {"id": 1, "login": "root", "is_admin": True}

        @app.get("/api/v1/repos/search")
        async def search(limit: int, sudo: str | None = None, q: str = "") -> Any:
            return {"data": [gt.shown(r, sudo) for r in gt.repos.values() if q in r.path]}

        @app.get("/api/v1/repositories/{repo_id}")
        async def by_id(repo_id: int) -> Any:
            return next(gt.shown(r) for r in gt.repos.values() if r.id == repo_id)

        @app.get("/api/v1/repos/{org}/{name}/teams")
        async def teams(org: str, name: str) -> Any:
            return [READERS] if gt.readers else []

        @app.get("/api/v1/teams/7")
        async def readers() -> Any:
            return READERS

        @app.get("/api/v1/teams/7/members")
        async def their_members() -> Any:
            return [gt.users[u] for u in gt.readers]

        @app.get("/api/v1/orgs/{org}/teams")
        async def org_teams(org: str) -> Any:
            return [{"id": 9, "name": "Owners", "permission": "owner"}]

        @app.get("/api/v1/teams/{team}/members")
        async def team(team: int) -> Any:
            return [gt.users[u] for people in gt.owners.values() for u in people]

        @app.get("/api/v1/repos/{org}/{name}/collaborators/{login}/permission")
        async def permission(org: str, name: str, login: str) -> Any:
            role = gt.repos[f"{org}/{name}"].people.get(login)
            return {"permission": "admin" if login in gt.owners.get(org, []) else role or "none"}

        app.mount("/", super().app())
        return app


@dataclass
class Office:
    env: Env
    gitea: Company
    instance: str
    docs: Repo

    async def call(self, method: str, path: str, *, tenant: Any = TENANT, **kw: Any) -> Any:
        headers = {"X-Caller-App": "wiki", "X-Tenant-Id": str(tenant)}
        return await self.env.http.request(
            method, f"/internal/v1/repos{path}", headers=headers, **kw
        )

    async def plan(self, uid: str) -> httpx.Response:
        asked = {"uid": uid, "instance_id": self.instance, "remote_id": str(self.docs.id)}
        return await self.call("GET", "/plan", params=asked)

    async def adopt(self, key: str = "p1", uid: str | None = None) -> httpx.Response:
        body = {
            "key": key,
            "uid": uid or self.env.sun.uid,
            "instance_id": self.instance,
            "remote_id": str(self.docs.id),
        }
        return await self.call("POST", "/adopt", json=body)


@pytest.fixture
async def office(env: Env) -> Office:
    gitea = Company()
    env.hosts.add(HOST, gitea.app())
    r = await env.http.post(
        "/v1/instances",
        json={
            "kind": "gitea",
            "name": "公司 Gitea",
            "base_url": f"https://{HOST}",
            "secret": ADMIN_TOKEN,
            "agent_mail_domain": "noreply.company.com",
        },
        headers=env.as_(env.admin),
    )
    assert r.status_code == 201, r.text
    instance = r.json()["instance_uuid"]
    for person, login in ((env.sun, "sunlei"), (env.wang, "wangfang")):
        there = gitea.add_user(login, person.email or "")
        await env.link(instance, person, there["id"])
    gitea.add_user("ci-bot", "ci@company.com")
    docs = Repo(gitea.new_id(), "backend/docs")
    docs.people = {"sunlei": "admin", "ci-bot": "write"}
    docs.push({"README.md": b"# docs\n"}, "init", WHO)
    gitea.repos[docs.path] = docs
    gitea.owners["backend"] = ["wangfang"]
    return Office(env, gitea, instance, docs)


async def test_only_repos_the_person_owns_are_offered(office: Office) -> None:
    other = Repo(office.gitea.new_id(), "product/handbook")
    other.people = {"sunlei": "write"}
    office.gitea.repos[other.path] = other
    r = await office.call("GET", "/choices", params={"uid": office.env.sun.uid})
    assert r.status_code == 200, r.text
    [docs] = r.json()["items"]
    assert (docs["path"], docs["instance_name"]) == ("backend/docs", "公司 Gitea")
    assert docs["used_by_key"] is None and docs["open_to_all"] is False
    assert (await office.adopt()).status_code == 201
    r = await office.call("GET", "/choices", params={"uid": office.env.sun.uid})
    assert r.json()["items"][0]["used_by_key"] == "p1"


async def test_what_cannot_be_listed_is_told(office: Office) -> None:
    await office.env.connect_gitlab()
    r = await office.call("GET", "/choices", params={"uid": "00000000-0000-7000-8000-00000000beef"})
    body = r.json()
    assert body["items"] == [] and len(body["notices"]) == 2
    assert any("没有关联你的账号" in n for n in body["notices"])
    assert any("GitLab" in n for n in body["notices"])


async def test_the_plan_lists_people_strangers_and_inherited_roles(office: Office) -> None:
    body = (await office.plan(office.env.sun.uid)).json()
    people = {m["username"]: m for m in body["members"]}
    assert people["sunlei"]["level"] == "OWNER" and people["sunlei"]["inherited"] is False
    assert people["wangfang"]["uid"] == office.env.wang.uid and people["wangfang"]["inherited"]
    assert people["ci-bot"]["uid"] is None and people["ci-bot"]["level"] == "WRITE"
    assert (body["push_rule"], body["too_many_files"]) == ("write", False)
    office.docs.people["sunlei"] = "write"
    r = await office.plan(office.env.sun.uid)
    assert r.status_code == 403 and r.json()["code"] == "NOT_REPO_OWNER"


@pytest.mark.parametrize(
    ("rules", "expected"),
    [
        ([{"rule_name": "main", "enable_push": True}], "write"),
        ([{"rule_name": "main", "enable_push": False}], "blocked"),
        ([{"rule_name": "m*", "enable_push": True, "enable_push_whitelist": True}], "blocked"),
        ([{"rule_name": "release/*", "enable_push": False}], "write"),
        (
            [
                {"rule_name": "*", "enable_push": False, "priority": 2},
                {"rule_name": "main", "enable_push": True, "priority": 1},
            ],
            "write",
        ),
    ],
)
async def test_push_rules_of_the_default_branch(
    office: Office, rules: list[dict[str, Any]], expected: str
) -> None:
    office.docs.rules = rules
    await office.adopt()
    assert (await office.call("GET", "/p1/push-rule")).json() == {"push_rule": expected}


async def test_adopting_changes_nothing_in_the_repo(office: Office) -> None:
    before = (len(office.docs.commits), dict(office.docs.people))
    r = await office.adopt()
    assert r.status_code == 201, r.text
    assert (r.json()["path"], r.json()["provided"]) == ("backend/docs", False)
    assert (len(office.docs.commits), office.docs.people) == before
    assert office.docs.rules == []
    assert (await office.adopt()).json() == r.json(), "同一个编号再调一次是同一个仓库"
    again = await office.adopt("p2")
    assert again.status_code == 409 and again.json()["code"] == "REPO_USED"
    r = await office.call("POST", "/heads", json={"keys": ["p1"]})
    assert r.json()[0]["commit"] == office.docs.commits[-1]["sha"]


async def test_a_team_limited_to_the_code_counts_by_what_it_may_do_there(office: Office) -> None:
    office.gitea.add_user("auditor", "auditor@company.com")
    office.gitea.readers = ["auditor"]
    body = (await office.plan(office.env.sun.uid)).json()
    [auditor] = [m for m in body["members"] if m["username"] == "auditor"]
    assert (auditor["level"], auditor["inherited"]) == ("READ", True)


async def test_another_company_cannot_reach_it(office: Office) -> None:
    asked = {
        "uid": office.env.sun.uid,
        "instance_id": office.instance,
        "remote_id": str(office.docs.id),
    }
    r = await office.call("GET", "/plan", params=asked, tenant=OTHER_TENANT)
    assert r.status_code == 404 and r.json()["code"] == "INSTANCE_NOT_FOUND"


async def test_too_many_files_are_refused(office: Office, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(office.env.app.state.coderepo.settings, "repo_max_files", 1)
    office.docs.push({"a.md": b"a", "b.md": b"b"}, "多了", WHO)
    assert (await office.plan(office.env.sun.uid)).json()["too_many_files"] is True
    r = await office.adopt()
    assert r.status_code == 422 and r.json()["code"] == "REPO_TOO_LARGE"


async def test_strangers_can_be_removed_but_linked_people_cannot(office: Office) -> None:
    await office.adopt()
    r = await office.call("GET", "/p1/members", params={"inherited": True})
    assert {m["username"] for m in r.json()} == {"sunlei", "wangfang", "ci-bot"}
    assert (await office.call("DELETE", "/p1/unlinked/ci-bot")).status_code == 204
    assert "ci-bot" not in office.docs.people
    r = await office.call("DELETE", "/p1/unlinked/sunlei")
    assert r.status_code == 409 and r.json()["code"] == "ACCOUNT_LINKED"
    r = await office.call("DELETE", "/p1/unlinked/wangfang")
    assert r.json()["code"] == "NOT_DIRECT_MEMBER"


async def test_an_account_is_made_when_someone_first_pulls(office: Office) -> None:
    await office.adopt()
    env = office.env
    new = env.uc.add(
        "钱进",
        "qianjin",
        email="qian.j@company.com",
        uid="00000000-0000-7000-8000-0000000000b1",
    )
    r = await office.call("PUT", f"/p1/accounts/{new.uid}")
    assert r.json()["outcome"] == "done", r.text
    assert "qianjin" in office.gitea.users
    wanted = {"members": [{"uid": new.uid, "level": "READ"}]}
    assert (await office.call("PUT", "/p1/members", json=wanted)).json()[0]["outcome"] == "done"
    assert office.docs.people["qianjin"] == "read"
    office.gitea.add_user("old", "zhou.h@company.com")
    dup = env.uc.add(
        "周航",
        "zhouhang",
        email="zhou.h@company.com",
        uid="00000000-0000-7000-8000-0000000000b2",
    )
    r = (await office.call("PUT", f"/p1/accounts/{dup.uid}")).json()
    assert r["outcome"] == "failed" and "已经有用" in r["reason"]
