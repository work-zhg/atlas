from __future__ import annotations

import json
import secrets
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .api import Api
from .config import Config

OPEN_LIMIT_S = 600
TENANTS = "/opscenter/api/tenants"


@dataclass
class Person:
    account: str
    password: str
    id: str = ""


@dataclass
class Company:
    id: str
    code: str
    name: str
    people: dict[str, Person] = field(default_factory=dict)

    def save(self, path: Path) -> None:
        path.touch(mode=0o600)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Company:
        data = json.loads(path.read_text(encoding="utf-8"))
        people = {who: Person(**p) for who, p in data.pop("people").items()}
        return cls(**data, people=people)


def platform_api(config: Config) -> Api:
    return Api(
        config.base_url,
        config.platform_tenant,
        config.platform_account,
        config.platform_password,
    )


def sign_in(config: Config, company: Company, who: str) -> Api:
    person = company.people[who]
    return Api(config.base_url, company.code, person.account, person.password)


def _new_password() -> str:
    return f"It-{secrets.token_urlsafe(14)}9a"


def _wait(ops: Api, tenant_id: str, kind: str) -> dict[str, Any]:
    deadline = time.monotonic() + OPEN_LIMIT_S
    while time.monotonic() < deadline:
        detail = ops.get(f"{TENANTS}/{tenant_id}")
        found = next((o for o in detail["operations"] if o["kind"] == kind), None)
        if found and found["status"] != "RUNNING":
            return found
        time.sleep(3)
    raise TimeoutError(f"{kind} {OPEN_LIMIT_S} 秒还没做完")


def _set_password(config: Config, company: Company, who: str) -> None:
    person = company.people[who]
    api = sign_in(config, company, who)
    password = _new_password()
    api.post(
        "/uc/api/v1/auth/password",
        {"old_password": person.password, "new_password": password},
    )
    api.close()
    person.password = password


def open_company(config: Config, who: str, name: str, apps: list[str]) -> Company:
    ops = platform_api(config)
    admin = {"account": "admin", "name": who, "email": "admin@example.com"}
    body = {"code": config.company_code, "name": name, "apps": apps, "admin": admin}
    created = ops.post(TENANTS, body)
    company = Company(created["tenant"]["id"], config.company_code, name)
    company.people[who] = Person("admin", created["temp_password"])
    company.save(config.state_file)

    done = _wait(ops, company.id, "OPEN")
    ops.close()
    if done["status"] != "DONE":
        raise RuntimeError(f"开通没有成功：{json.dumps(done, ensure_ascii=False)[:2000]}")

    _set_password(config, company, who)
    company.save(config.state_file)
    api = sign_in(config, company, who)
    company.people[who].id = api.get("/uc/api/v1/auth/me")["user"]["id"]
    api.close()
    company.save(config.state_file)
    return company


def add_person(
    config: Config, company: Company, admin: Api, who: str, account: str, roles: dict[str, str]
) -> None:
    tree = admin.get("/uc/api/v1/depts/tree")
    root = tree[0] if isinstance(tree, list) else tree
    created = admin.post(
        "/uc/api/v1/users",
        {
            "name": who,
            "account": account,
            "email": f"{account}@example.com",
            "dept_id": root["id"],
        },
    )
    user_id = created["user"]["id"]
    company.people[who] = Person(account, created["temp_password"], user_id)
    company.save(config.state_file)
    _set_password(config, company, who)
    company.save(config.state_file)

    apps = {a["code"]: a["id"] for a in admin.get("/uc/api/v1/apps")}
    for app, role in roles.items():
        known = {r["code"]: r["id"] for r in admin.get(f"/uc/api/v1/apps/{apps[app]}/roles")}
        admin.post(
            "/uc/api/v1/grants",
            {
                "kind": "role",
                "target_ids": [known[role]],
                "subjects": [{"type": "user", "id": user_id}],
                "include_sub": False,
            },
        )


def close_company(config: Config) -> dict[str, Any]:
    company = Company.load(config.state_file)
    ops = platform_api(config)
    ops.post(f"{TENANTS}/{company.id}/suspend", {"reason": "集成测试跑完了"})
    _wait(ops, company.id, "SUSPEND")
    ops.post(f"{TENANTS}/{company.id}/close", {"confirm_code": company.code})
    done = _wait(ops, company.id, "CLOSE")
    ops.close()
    return done
