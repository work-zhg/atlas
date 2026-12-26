from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, sign_in_page
from atlas_itest.company import Company, add_person, open_company, sign_in
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.fakemodel import FakeModel, Usage
from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

ADMIN = "甲管理员"
MEMBER = "甲成员一"
APPS = ["atlas", "model-gateway", "memory", "skill", "mcp-gateway"]
CHAT_MODEL = "itest-chat"
SYSTEM_MODEL = "itest-system"
CAPS = {
    "tools": True,
    "vision": False,
    "thinking": "none",
    "context_window": 200_000,
    "max_output": 8192,
}


@dataclass(frozen=True)
class Agent:
    id: str
    name: str


@pytest.fixture(scope="session")
def config() -> Config:
    return Config.load()


@pytest.fixture(scope="session")
def db(config: Config) -> Database:
    return Database(config)


@pytest.fixture(scope="session")
def company(config: Config) -> Company:
    if config.state_file.exists():
        return Company.load(config.state_file)
    return open_company(config, ADMIN, "集成测试甲（临时）", APPS)


@pytest.fixture(scope="session")
def admin(config: Config, company: Company) -> Iterator[Api]:
    api = sign_in(config, company, ADMIN)
    yield api
    api.close()


@pytest.fixture(scope="session")
def member(config: Config, company: Company, admin: Api) -> str:
    if MEMBER not in company.people:
        add_person(config, company, admin, MEMBER, "member1", {"atlas": "ATLAS_MEMBER"})
    return MEMBER


def _register_model(admin: Api, account_id: str, name: str) -> None:
    admin.post(
        "/model/api/v1/models",
        {
            "name": name,
            "display_name": name,
            "visibility": "public",
            "caps": CAPS,
            "routes": [{"account_id": account_id, "upstream_model": name}],
        },
    )


def _allow_models(admin: Api, names: list[str]) -> None:
    for key in admin.get("/model/api/v1/keys", key_type="client", limit=200)["data"]:
        models = [m["name"] for m in key["models"]]
        missing = [n for n in names if n not in models]
        if missing:
            admin.put(f"/model/api/v1/keys/{key['id']}", {"models": models + missing})


@pytest.fixture(scope="session")
def models(config: Config, admin: Api) -> None:
    known = {m["name"] for m in admin.get("/model/api/v1/models")}
    if CHAT_MODEL not in known:
        account = admin.post(
            "/model/api/v1/accounts",
            {
                "name": "集成测试假模型",
                "provider": "custom_anthropic",
                "endpoints": {"anthropic": config.model_url},
                "secret": "demo_itest",
            },
        )
        _register_model(admin, account["id"], CHAT_MODEL)
        _register_model(admin, account["id"], SYSTEM_MODEL)
    _allow_models(admin, [CHAT_MODEL, SYSTEM_MODEL])
    for purpose in admin.get("/atlas/v1/service-models"):
        admin.put(
            f"/atlas/v1/service-models/{purpose['purpose']}",
            {
                "client_type": purpose["client_type"] or purpose["default_client_type"],
                "client_code": purpose["client_code"] or purpose["default_client_code"],
                "model": SYSTEM_MODEL,
            },
        )


@pytest.fixture
def fake_model(config: Config, models: None) -> FakeModel:
    fake = FakeModel(config.model_control_url)
    fake.reset()
    fake.answer("测试标题", model=SYSTEM_MODEL, usage=Usage(10, 5))
    return fake


def _spec(prompt: str) -> dict[str, Any]:
    return {
        "system_prompt": prompt,
        "model": {"model": CHAT_MODEL, "max_output_tokens": 1024},
        "tool_names": [],
    }


@pytest.fixture(scope="session")
def plain_agent(admin: Api, company: Company, member: str, models: None) -> Agent:
    slug, name = "itest-plain", "一问一答"
    found = admin.get("/atlas/v1/agents", limit=100)["data"]
    agent = next((a for a in found if a["slug"] == slug), None)
    if agent is None:
        agent = admin.post(
            "/atlas/v1/agents",
            {"slug": slug, "name": name, "spec": _spec("你是测试助手。"), "auth_subject": "user"},
        )
        if agent["status"] == "draft":
            admin.post(f"/atlas/v1/agents/{agent['id']}/publish", {"note": "初版"})
        subject = {"type": "user", "id": company.people[member].id}
        admin.post(
            f"/atlas/v1/agents/{agent['id']}/grants", {"level": "READ", "subjects": [subject]}
        )
        _allow_models(admin, [CHAT_MODEL])
    return Agent(agent["id"], name)


@pytest.fixture(scope="session")
def browser(config: Config) -> Iterator[Browser]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=config.chromium, args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        yield browser
        browser.close()


@pytest.fixture
def case_id(request: pytest.FixtureRequest) -> str:
    return request.node.get_closest_marker("case").args[0]


@pytest.fixture
def context(browser: Browser, config: Config, case_id: str) -> Iterator[BrowserContext]:
    context = browser.new_context(
        viewport={"width": 1440, "height": 900}, locale="zh-CN", timezone_id="Asia/Shanghai"
    )
    context.set_default_timeout(20_000)
    yield context
    context.close()


@pytest.fixture
def member_page(context: BrowserContext, config: Config, company: Company, member: str) -> Page:
    url = f"{config.base_url}/atlas-ui"
    return sign_in_page(context, url, company.code, company.people[member])


@pytest.fixture
def problems(member_page: Page) -> PageProblems:
    return PageProblems(member_page)


@pytest.fixture
def screens(member_page: Page, config: Config, case_id: str) -> Screens:
    return Screens(member_page, config.report_dir, case_id)
