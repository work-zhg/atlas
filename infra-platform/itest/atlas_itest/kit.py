from __future__ import annotations

import fcntl
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Barrier
from typing import Any

from .api import Api
from .company import Company, Person, add_person, role_id, root_dept, sign_in
from .config import Config
from .db import Database

UC = "/uc/api/v1"


@dataclass(frozen=True)
class Dept:
    id: str
    name: str


@dataclass
class Kit:
    config: Config
    company: Company
    admin: Api
    admin_name: str
    mark: str
    db: Database
    database: str
    _count: int = 0
    _names: dict[str, str] = field(default_factory=dict)

    def named(self, what: str) -> str:
        return f"{what}{self.mark}"

    def dept(self, what: str, parent: str = "") -> Dept:
        name = self.named(what)
        made = self.admin.post(
            f"{UC}/depts", {"parent_id": parent or root_dept(self.admin)["id"], "name": name}
        )
        return Dept(made["id"], name)

    def account(self) -> str:
        self._count += 1
        return f"t{self.mark.lower()}.{self._count}"

    def person(
        self,
        what: str,
        roles: dict[str, str] | None = None,
        dept: Dept | None = None,
        phone: str | None = None,
        active: bool = True,
    ) -> str:
        who = self.named(what)
        dept_id = dept.id if dept else ""
        account = self.account()
        add_person(
            self.config, self.company, self.admin, who, account, roles, dept_id, phone, active
        )
        return who

    def __getitem__(self, who: str) -> Person:
        return self.company.people[who]

    def role(self, app: str, code: str) -> str:
        return role_id(self.admin, app, code)

    def copy_role(self, app: str, source: str, what: str) -> dict[str, Any]:
        source_id = self.role(app, source)
        app_id = next(a["id"] for a in self.admin.get(f"{UC}/apps") if a["code"] == app)
        self._count += 1
        code = f"T_{self.mark}_{self._count}"
        body = {"name": self.named(what), "code": code, "copy_from": source_id}
        return self.admin.post(f"{UC}/apps/{app_id}/roles", body)

    def grant(
        self, target: str, kind: str, subject: tuple[str, str], include_sub: bool = False
    ) -> None:
        self.admin.post(
            f"{UC}/grants",
            {
                "kind": kind,
                "target_ids": [target],
                "subjects": [{"type": subject[0], "id": subject[1]}],
                "include_sub": include_sub,
            },
        )

    def audits(self, target: str, *actions: str) -> list[dict[str, Any]]:
        return self.db.rows(
            "atlas_usercenter",
            "SELECT action, actor_uuid::text AS actor, detail::text AS detail FROM uc_audit_event"
            " WHERE target_uuid = %(id)s AND action = ANY(%(actions)s) ORDER BY id",
            id=target,
            actions=list(actions),
        )

    def rows(self, query: str, database: str = "", **params: Any) -> list[dict[str, Any]]:
        return self.db.rows(database or self.database, query, **params)

    @property
    def admin_id(self) -> str:
        return self.company.people[self.admin_name].id


def settle(config: Config, label: str, people: dict[str, dict[str, str]], admin: str) -> Company:
    file = config.company_file(label)
    with Path(f"{file}.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        company = Company.load(file)
        missing = [who for who in people if who not in company.people]
        if missing:
            api = sign_in(config, company, admin)
            for who in missing:
                account = f"fixed{len(company.people)}"
                add_person(config, company, api, who, account, people[who])
            api.close()
        return company


def until(check: Callable[[], bool], limit_s: float, every_s: float = 10) -> float:
    started = time.monotonic()
    while True:
        if check():
            return time.monotonic() - started
        if time.monotonic() - started > limit_s:
            raise AssertionError(f"等了 {limit_s:.0f} 秒还没变")
        time.sleep(every_s)


def at_once[T](call: Callable[[], T], times: int = 2) -> list[T]:
    gate = Barrier(times)

    def go(_: int) -> T:
        gate.wait()
        return call()

    with ThreadPoolExecutor(times) as pool:
        return list(pool.map(go, range(times)))
