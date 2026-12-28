from __future__ import annotations

from .api import Api
from .company import Company, add_person, platform_api
from .config import Config

UC = "/uc/api/v1"
LABEL = "platform"
EVERY = "全部运营模块"
ROLES = {"平台值班员": {"opscenter": "OPS_AUDITOR"}, "平台审计员": {"kms": "KMS_AUDITOR"}}
LEVELS = {
    "平台运营员": {"OpsTenant": "WRITE"},
    "平台值班员": {EVERY: "READ"},
    "监控运营员": {"OpsMonitoring": "WRITE"},
    "平台编辑员": {},
    "平台审计员": {},
}


def _allow(admin: Api, user_id: str, levels: dict[str, str]) -> None:
    subjects = [{"type": "user", "id": user_id}]
    ops = {t["code"]: t["id"] for t in admin.get(f"{UC}/data-types") if t["code"].startswith("Ops")}
    for code, level in levels.items():
        for type_id in ops.values() if code == EVERY else [ops[code]]:
            body = {"level": level, "subjects": subjects, "include_sub": False}
            admin.post(f"{UC}/data-types/{type_id}/acl", body)


def hire(config: Config, mark: str) -> Company:
    admin = platform_api(config)
    me = admin.get(f"{UC}/auth/me")
    path = str(config.company_file(LABEL))
    company = Company(me["tenant"]["id"], config.platform_tenant, me["tenant"]["name"], path)
    for n, (who, levels) in enumerate(LEVELS.items(), 1):
        person = add_person(config, company, admin, who, f"{mark}.{n}", ROLES.get(who))
        _allow(admin, person.id, levels)
    admin.close()
    return company


def dismiss(config: Config) -> list[str]:
    admin = platform_api(config)
    company = Company.load(config.company_file(LABEL))
    for person in company.people.values():
        admin.post(f"{UC}/users/{person.id}/disable", {"reason": "集成测试用完"})
    admin.close()
    return [p.account for p in company.people.values()]
