from __future__ import annotations

import json
import secrets
import time
from collections.abc import Collection
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .api import Api
from .config import Config

OPEN_LIMIT_S = 600
TENANTS = "/opscenter/api/tenants"
APPS = "/opscenter/api/systems/usercenter/proxy/apps"


@dataclass
class Person:
    account: str
    password: str = field(repr=False)
    id: str = ""


@dataclass
class Company:
    id: str
    code: str
    name: str
    path: str
    people: dict[str, Person] = field(default_factory=dict)

    def save(self) -> None:
        path = Path(self.path)
        path.touch(mode=0o600)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Company:
        data = json.loads(path.read_text(encoding="utf-8"))
        people = {who: Person(**p) for who, p in data.pop("people").items()}
        return cls(**{**data, "path": str(path)}, people=people)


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


def new_password() -> str:
    return f"It-{secrets.token_urlsafe(14)}9a"


def all_but(ops: Api, wanted: Collection[str]) -> list[str]:
    return [
        a["code"]
        for a in ops.get(APPS)
        if a["code"] and not a["is_builtin"] and not a["system_only"] and a["code"] not in wanted
    ]


def _wait(ops: Api, tenant_id: str, kind: str) -> dict[str, Any]:
    deadline = time.monotonic() + OPEN_LIMIT_S
    while time.monotonic() < deadline:
        detail = ops.get(f"{TENANTS}/{tenant_id}")
        found = next((o for o in detail["operations"] if o["kind"] == kind), None)
        if found and found["status"] != "RUNNING":
            return found
        time.sleep(3)
    raise TimeoutError(f"{kind} {OPEN_LIMIT_S} 秒还没做完")


def change_password(config: Config, company: Company, who: str) -> None:
    person = company.people[who]
    api = sign_in(config, company, who)
    password = new_password()
    api.post(
        "/uc/api/v1/auth/password",
        {"old_password": person.password, "new_password": password},
    )
    api.sign_out()
    person.password = password
    company.save()


def open_company(
    config: Config, label: str, code: str, who: str, name: str, apps: list[str]
) -> Company:
    ops = platform_api(config)
    admin = {"account": "admin", "name": who, "email": "admin@example.com"}
    body = {"code": code, "name": name, "blocked_apps": all_but(ops, apps), "admin": admin}
    created = ops.post(TENANTS, body)
    path = str(config.company_file(label))
    company = Company(created["tenant"]["id"], code, name, path)
    company.people[who] = Person("admin", created["temp_password"])
    company.save()

    done = _wait(ops, company.id, "OPEN")
    ops.close()
    if done["status"] != "DONE":
        raise RuntimeError(f"开通没有成功：{json.dumps(done, ensure_ascii=False)[:2000]}")

    change_password(config, company, who)
    api = sign_in(config, company, who)
    company.people[who].id = api.get("/uc/api/v1/auth/me")["user"]["id"]
    api.close()
    company.save()
    return company


def root_dept(admin: Api) -> dict[str, Any]:
    return next(d for d in admin.get("/uc/api/v1/depts/tree") if not d["parent_id"])


def add_person(
    config: Config,
    company: Company,
    admin: Api,
    who: str,
    account: str,
    roles: dict[str, str] | None = None,
    dept_id: str = "",
    phone: str | None = None,
    active: bool = True,
) -> Person:
    created = admin.post(
        "/uc/api/v1/users",
        {
            "name": who,
            "account": account,
            "email": f"{account}@example.com",
            "phone": phone,
            "dept_id": dept_id or root_dept(admin)["id"],
        },
    )
    person = Person(account, created["temp_password"], created["user"]["id"])
    company.people[who] = person
    company.save()
    if active:
        change_password(config, company, who)
    for app, role in (roles or {}).items():
        grant_role(admin, person.id, app, role)
    return person


def role_id(admin: Api, app: str, role: str) -> str:
    return next(
        r["id"]
        for group in admin.get("/uc/api/v1/roles")
        if app in (group["app"]["code"], group["app"]["name"])
        for r in group["roles"]
        if r["code"] == role
    )


def grant_role(admin: Api, user_id: str, app: str, role: str) -> None:
    admin.post(
        "/uc/api/v1/grants",
        {
            "kind": "role",
            "target_ids": [role_id(admin, app, role)],
            "subjects": [{"type": "user", "id": user_id}],
            "include_sub": False,
        },
    )


def close_company(config: Config, company: Company) -> dict[str, Any]:
    ops = platform_api(config)
    ops.post(f"{TENANTS}/{company.id}/suspend", {"reason": "集成测试跑完了"})
    _wait(ops, company.id, "SUSPEND")
    ops.post(f"{TENANTS}/{company.id}/close", {"confirm_code": company.code})
    done = _wait(ops, company.id, "CLOSE")
    ops.close()
    return done
