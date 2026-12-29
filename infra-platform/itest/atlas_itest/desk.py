from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .api import Api
from .company import TENANTS, Company, Person, all_but, change_password, sign_in
from .config import Config
from .db import Database
from .kit import until

OPS = "/opscenter/api"
BOSS = "丙管理员"
SETTLE_S = 300
BASIC = ("atlas", "skill", "mcp-gateway", "model-gateway", "memory")


@dataclass
class Desk:
    config: Config
    api: Api
    db: Database
    mark: str
    folder: Path
    opened: list[str] = field(default_factory=list)
    _count: int = 0

    def code(self) -> str:
        self._count += 1
        return f"itest-{self.mark}-{self._count}"

    def open(
        self, what: str, *apps: str, setup: dict[str, Any] | None = None, first_login: bool = True
    ) -> Company:
        code = self.code()
        body = {
            "code": code,
            "name": f"{what}{self.mark}",
            "blocked_apps": all_but(self.api, apps),
            "admin": {"account": "admin", "name": BOSS, "email": "admin@example.com"},
            "setup": setup or {},
        }
        made = self.api.post(TENANTS, body)
        company = self.keep(made["tenant"], made["temp_password"])
        self.settled(company)
        if first_login:
            change_password(self.config, company, BOSS)
        return company

    def keep(self, tenant: dict[str, Any], password: str, account: str = "admin") -> Company:
        self.opened.append(tenant["id"])
        path = str(self.folder / f"{tenant['code']}.json")
        company = Company(tenant["id"], tenant["code"], tenant["name"], path)
        company.people[BOSS] = Person(account, password)
        company.save()
        return company

    def find(self, code: str) -> dict[str, Any]:
        found = self.api.get(TENANTS, q=code)["data"]
        return next(t for t in found if t["code"] == code)

    def settled(self, company: Company) -> float:
        running = (
            "SELECT id FROM ops_tenant_operation WHERE tenant_uuid = %(t)s AND status = 'RUNNING'"
        )

        def done() -> bool:
            return not self.rows("atlas_opscenter", running, t=company.id)

        return until(done, SETTLE_S, 2)

    def boss(self, company: Company) -> Api:
        return sign_in(self.config, company, BOSS)

    def rows(self, database: str, query: str, **params: Any) -> list[dict[str, Any]]:
        return self.db.rows(database, query, **params)

    def tenant(self, company: Company) -> dict[str, Any]:
        (found,) = self.rows(
            "atlas_usercenter",
            "SELECT status, expires_at, max_users FROM uc_tenant WHERE uuid = %(t)s",
            t=company.id,
        )
        return found

    def audits(self, company: Company, action: str) -> list[dict[str, Any]]:
        return self.rows(
            "atlas_opscenter",
            "SELECT action, module, operator_name, result, finished_at, detail::text AS detail"
            " FROM ops_audit WHERE tenant_uuid = %(t)s AND action = %(a)s ORDER BY id",
            t=company.id,
            a=action,
        )

    def kinds(self, company: Company, kind: str) -> list[dict[str, Any]]:
        return self.rows(
            "atlas_opscenter",
            "SELECT operation_uuid, kind, status, initiator, reason, params::text AS params"
            " FROM ops_tenant_operation WHERE tenant_uuid = %(t)s AND kind = %(k)s ORDER BY id",
            t=company.id,
            k=kind,
        )

    def close_all(self) -> list[str]:
        left = []
        for tenant_id in self.opened:
            now = self.rows(
                "atlas_usercenter",
                "SELECT code, status FROM uc_tenant WHERE uuid = %(t)s",
                t=tenant_id,
            )
            if not now:
                continue
            code, status = now[0]["code"], now[0]["status"]
            company = Company(tenant_id, code, code, "")
            try:
                self.settled(company)
                if status == "active":
                    self.api.post(f"{TENANTS}/{tenant_id}/suspend", {"reason": "集成测试跑完了"})
                    self.settled(company)
                if status != "closed":
                    self.api.post(f"{TENANTS}/{tenant_id}/close", {"confirm_code": code})
            except Exception as error:
                left.append(f"{code}：{error}")
        return left
