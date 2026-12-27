from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from atlas_itest.api import Api
from atlas_itest.company import Company, add_person, new_password
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.kit import Kit, until
from playwright.sync_api import Page

pytest_plugins = ["atlas_itest.plugin"]

ADMIN = "甲管理员"
API = "/coderepo/v1"
UI = "/coderepo-ui"
UC = "/uc/api/v1"
DATA_CODE = "CodeRepoInstance"
AGENT_MAIL = "agents.itest.invalid"
REPLICA_TRIES = 12
DIRECTORY_LAG_S = 330
PEOPLE = 45


@dataclass(frozen=True)
class RemoteUser:
    name: str
    password: str
    email: str


class Gitea:
    def __init__(self, spec: dict[str, Any], shell: str) -> None:
        self.name = spec["name"]
        self.url = spec["url"]
        self.ssh_port = spec["ssh_port"]
        self.admin = (spec["admin"], spec["password"])
        self._shell = shell
        self._http = httpx.Client(
            base_url=f"{spec['api']}/api/v1",
            timeout=30,
            trust_env=False,
            limits=httpx.Limits(max_keepalive_connections=0),
        )

    def send(
        self, method: str, path: str, auth: tuple[str, str] | None = None, body: Any = None
    ) -> httpx.Response:
        return self._http.request(method, path, auth=auth or self.admin, json=body)

    def call(self, method: str, path: str, body: Any = None) -> Any:
        response = self.send(method, path, body=body)
        assert response.is_success, f"{method} {path} {response.status_code} {response.text[:200]}"
        return response.json() if response.content else None

    def user(self, name: str, email: str) -> RemoteUser:
        made = RemoteUser(name, new_password(), email)
        body = {
            "username": name,
            "email": email,
            "password": made.password,
            "must_change_password": False,
        }
        self.call("POST", "/admin/users", body)
        return made

    def token(self, mark: str, user: RemoteUser | None = None) -> str:
        auth = (user.name, user.password) if user else self.admin
        body = {"name": mark, "scopes": ["all"]}
        response = self.send("POST", f"/users/{auth[0]}/tokens", auth, body)
        assert response.is_success, response.text
        return response.json()["sha1"]

    def revoke(self, mark: str) -> None:
        self.call("DELETE", f"/users/{self.admin[0]}/tokens/{mark}")

    def repo(self, name: str, private: bool = True) -> str:
        body = {"name": name, "private": private, "auto_init": True}
        return self.call("POST", f"/admin/users/{self.admin[0]}/repos", body)["full_name"]

    def join(self, repo: str, user: str, role: str) -> None:
        self.call("PUT", f"/repos/{repo}/collaborators/{user}", {"permission": role})

    def members(self, repo: str) -> dict[str, str]:
        found = {}
        for user in self.call("GET", f"/repos/{repo}/collaborators"):
            path = f"/repos/{repo}/collaborators/{user['login']}/permission"
            found[user["login"]] = self.call("GET", path)["permission"]
        return found

    def find(self, name: str) -> dict[str, Any] | None:
        response = self.send("GET", f"/users/{name}")
        return response.json() if response.is_success else None

    def keys(self, name: str) -> list[dict[str, Any]]:
        return self.call("GET", f"/users/{name}/keys")

    def can_sign_in(self, user: RemoteUser) -> bool:
        return self.send("GET", "/user", (user.name, user.password)).is_success

    def git(self, key: Path, *command: str, at: Path) -> subprocess.CompletedProcess[str]:
        options = (
            "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o IdentitiesOnly=yes"
        )
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(at),
            "GIT_SSH_COMMAND": f"ssh -F /dev/null -i {key} {options}",
        }
        return subprocess.run(
            ["git", *command], cwd=at, env=env, capture_output=True, text=True, timeout=90
        )

    def ssh_url(self, repo: str) -> str:
        return f"ssh://git@127.0.0.1:{self.ssh_port}/{repo}.git"

    def pull(self, key: Path, repo: str) -> bool:
        return self.git(key, "ls-remote", self.ssh_url(repo), at=key.parent).returncode == 0

    def running(self, on: bool) -> None:
        app, signal = (self.name, "CONT") if on else ("nobody", "STOP")
        patch = f'{{"spec":{{"selector":{{"app":"{app}"}}}}}}'
        kubectl = "KUBECONFIG=/etc/kubernetes/admin.conf kubectl -n atlas-itest"
        for command in (
            f"{kubectl} exec {self.name} -- sh -c 'kill -{signal} $(pidof gitea)'",
            f"{kubectl} patch svc {self.name} -p '{patch}'",
        ):
            subprocess.run([self._shell, command], check=True, capture_output=True, timeout=60)
        if on:
            until(self.answers, 60, 2)

    def answers(self) -> bool:
        try:
            return self.send("GET", "/version").is_success
        except httpx.TransportError:
            return False


@dataclass
class Lab(Kit):
    sign_in: Callable[[str], Api] = field(default=lambda _who: None)  # type: ignore[assignment,return-value]
    hosts: list[Gitea] = field(default_factory=list)
    pool: Iterator[str] = field(default_factory=lambda: iter(()))

    def person(self, *_: Any, **__: Any) -> str:
        return next(self.pool)

    def api(self, who: str) -> Api:
        return self.sign_in(who)

    def slug(self, what: str) -> str:
        return f"{what}-{self.mark.lower()}"

    def token_name(self, host: Gitea) -> str:
        return f"{self.mark}-{host.name}"

    def connect(self, host: Gitea, what: str = "测试实例") -> dict[str, Any]:
        body = {
            "kind": "gitea",
            "base_url": host.url,
            "secret": host.token(self.token_name(host)),
            "name": self.named(what),
            "human_username_rule": "same_as_account",
            "agent_prefix": "atlas-",
            "agent_mail_domain": AGENT_MAIL,
        }
        return self.admin.post(f"{API}/instances", body)

    def share(self, instance: dict[str, Any], who: str, level: str) -> None:
        found = self.admin.get(f"{UC}/data", scope="all", data_code=DATA_CODE, q=instance["name"])
        (data,) = [d for d in found["items"] if d["data_id"] == instance["instance_uuid"]]
        body = {"level": level, "subjects": [{"type": "user", "id": self[who].id}]}
        self.admin.post(f"{UC}/data/{data['id']}/acl", body)
        self.wait_level(instance, who, level)

    def wait_level(self, instance: dict[str, Any], who: str, level: str) -> None:
        def arrived() -> bool:
            seen = self.api(who).get(f"{API}/instances")
            return any(
                i["instance_uuid"] == instance["instance_uuid"] and i["level"] == level
                for i in seen
            )

        until(arrived, 90, 3)

    def at(self, instance: dict[str, Any], path: str = "") -> str:
        return f"{API}/instances/{instance['instance_uuid']}{path}"

    def accounts(self, instance: dict[str, Any], who: str = "") -> list[dict[str, Any]]:
        found = self.rows(
            "SELECT * FROM cr_account WHERE instance_uuid = %(i)s ORDER BY id",
            i=instance["instance_uuid"],
        )
        return [r for r in found if not who or r["subject_uid"] == self[who].id]

    def instance(self, instance_uuid: str) -> list[dict[str, Any]]:
        return self.rows("SELECT * FROM cr_instance WHERE instance_uuid = %(i)s", i=instance_uuid)


def whole_category(admin: Api, user_id: str) -> None:
    if admin.get(f"{API}/me")["can_connect"]:
        return
    (kind,) = [t for t in admin.get(f"{UC}/data-types") if t["code"] == DATA_CODE]
    body = {"level": "OWNER", "subjects": [{"type": "user", "id": user_id}]}
    admin.post(f"{UC}/data-types/{kind['id']}/acl", body)
    until(lambda: admin.get(f"{API}/me")["can_connect"], 90, 3)


@pytest.fixture(scope="session")
def crowd(
    config: Config,
    companies: Any,
    api_as: Callable[[Company, str], Api],
    tmp_path_factory: pytest.TempPathFactory,
    run_mark: str,
) -> tuple[Company, Iterator[str]]:
    base = companies[os.environ.get("ITEST_COMPANY", "jia")]
    admin = api_as(base, ADMIN)
    file = tmp_path_factory.mktemp("people") / "company.json"
    copy = Company(base.id, base.code, base.name, str(file))
    names = [f"成员{n:02d}号{run_mark}" for n in range(PEOPLE)]
    for n, who in enumerate(names):
        add_person(config, copy, admin, who, f"cr{run_mark}.{n}")
    copy.people[ADMIN] = base.people[ADMIN]
    whole_category(admin, base.people[ADMIN].id)

    def arrived() -> bool:
        return all(admin.get(f"{API}/directory", q=names[-1]) for _ in range(REPLICA_TRIES))

    waited = until(arrived, DIRECTORY_LAG_S, 5)
    print(f"新建的人过了 {waited:.0f} 秒出现在成员里")
    return copy, iter(names)


@pytest.fixture
def lab(
    config: Config,
    crowd: tuple[Company, Iterator[str]],
    api_as: Callable[[Company, str], Api],
    db: Database,
    case_id: str,
) -> Iterator[Lab]:
    copy, pool = crowd
    admin = api_as(copy, ADMIN)
    mark = f"{case_id.replace('-', '')}{time.strftime('%H%M%S')}"
    hosts = [Gitea(spec, config.server_shell) for spec in config.gitea]

    def clean() -> None:
        for each in admin.get(f"{API}/instances"):
            admin.delete(f"{API}/instances/{each['instance_uuid']}")

    clean()
    yield Lab(
        config,
        copy,
        admin,
        ADMIN,
        mark,
        db,
        "atlas_coderepo",
        sign_in=lambda who: api_as(copy, who),
        hosts=hosts,
        pool=pool,
    )
    clean()


@pytest.fixture
def ui(lab: Lab, page_as: Callable[[Company, str, str], Page]) -> Callable[[str, str], Page]:
    return lambda who, path: page_as(lab.company, who, f"{UI}{path}")


def member_url(lab: Lab, instance: dict[str, Any], who: str) -> str:
    return f"/i/{instance['instance_uuid']}/members/{lab[who].id}"


def goto(lab: Lab, page: Page, path: str) -> None:
    page.goto(f"{lab.config.base_url}{UI}{path}")


def new_key(folder: Path, comment: str) -> Path:
    path = folder / comment
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", comment, "-f", str(path)], check=True
    )
    return path


def public(key: Path) -> str:
    return key.with_name(f"{key.name}.pub").read_text().strip()
