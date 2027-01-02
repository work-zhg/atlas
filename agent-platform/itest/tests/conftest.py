from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from atlas_itest.api import Api
from atlas_itest.browser import button
from atlas_itest.company import Company
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.inside import post_inside
from atlas_itest.kit import Kit, settle, until
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

ADMIN = "甲管理员"
BUILDER = "甲构建者"
MEMBER = "甲成员一"
MEMBER_2 = "甲成员二"
NOBODY = "甲无角色"
OTHER_ADMIN = "乙管理员"
PEOPLE = {
    BUILDER: {"atlas": "ATLAS_BUILDER"},
    MEMBER: {"atlas": "ATLAS_MEMBER"},
    MEMBER_2: {"atlas": "ATLAS_MEMBER"},
    NOBODY: {},
}
ATLAS = "/atlas/v1"
MCP = "/mcp/api/v1"
UI = "/atlas-ui"
IDLE_LIMIT_S = 20
ANSWER_LIMIT_S = 300
TASKS = f"{ATLAS}/scheduled-tasks"
NOTICES = f"{ATLAS}/notifications"
ZONE = "Asia/Shanghai"
FIRE_ENDED = ("done", "failed", "not_started", "skipped", "cancelled")
PLAIN = "你是测试助手。用户让你回复什么就只回复什么，不加标点、不解释、不用工具。"
WORKER = (
    "你是测试助手，严格按用户给的步骤做：每一步都用工具真的去做，不要只说不做；"
    "不多做一步，不检查，不解释；做完按用户的要求只回复一句话。"
)


@dataclass(frozen=True)
class Agent:
    id: str
    name: str


@dataclass
class Lab(Kit):
    apis: dict[str, Api] = field(default_factory=dict)
    sign_in: Callable[[Company, str], Api] | None = None

    def api(self, who: str) -> Api:
        assert self.sign_in is not None
        return self.sign_in(self.company, who)

    def model_title(self) -> str:
        listed = self.api(BUILDER).get(f"{ATLAS}/models")["data"]
        (title,) = [m["display_name"] for m in listed if m["model"] == self.config.chat_model]
        return title

    def spec(self, prompt: str, tools: list[str], **more: Any) -> dict[str, Any]:
        model = {"model": self.config.chat_model, "max_output_tokens": 4096}
        return {"system_prompt": prompt, "model": model, "tool_names": tools, **more}

    def agent(
        self,
        what: str,
        prompt: str = PLAIN,
        tools: list[str] | None = None,
        mode: str = "auto",
        readers: tuple[str, ...] = (MEMBER,),
        owner: str = BUILDER,
        subject: str = "user",
        **more: Any,
    ) -> Agent:
        api = self.api(owner)
        spec = self.spec(prompt, tools or [], **more)
        spec["approval"] = {"default_mode": mode, "allowed_modes": ["plan", "manual", "auto"]}
        name = self.named(what)
        body = {"slug": self.slug(), "name": name, "spec": spec, "auth_subject": subject}
        made = api.post(f"{ATLAS}/agents", body)
        if made["status"] == "draft":
            api.post(f"{ATLAS}/agents/{made['id']}/publish", {"note": "初版"})
        if readers:
            subjects = [{"type": "user", "id": self[r].id} for r in readers]
            api.post(f"{ATLAS}/agents/{made['id']}/grants", {"level": "READ", "subjects": subjects})
        return Agent(made["id"], name)

    def slug(self) -> str:
        self._count += 1
        return f"t{self.mark.lower()}-{self._count}"

    def thread(self, who: str, agent: Agent, **more: Any) -> str:
        return self.api(who).post(f"{ATLAS}/threads", {"agent_id": agent.id, **more})["id"]

    def ask(self, who: str, thread: str, text: str, mode: str | None = None) -> str:
        body = {"content": [{"type": "text", "text": text}], "approval_mode": mode}
        return self.api(who).post(f"{ATLAS}/threads/{thread}/runs", body)["run_id"]

    def finished(self, who: str, run: str, limit_s: float = ANSWER_LIMIT_S) -> dict[str, Any]:
        deadline = time.monotonic() + limit_s
        while time.monotonic() < deadline:
            found = self.api(who).get(f"{ATLAS}/runs/{run}")
            if found["status"] in ("succeeded", "failed", "cancelled", "interrupted"):
                return found
            time.sleep(2)
        raise AssertionError(f"{limit_s:.0f} 秒还没跑完：{found['status']}")

    def chatted(self, who: str, agent: Agent, *texts: str) -> str:
        thread = self.thread(who, agent)
        for text in texts:
            done = self.finished(who, self.ask(who, thread, text))
            assert done["status"] == "succeeded", done
        return thread

    def runs(self, thread: str) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT r.*, r.run_uuid::text AS uuid FROM run r"
            " WHERE thread_uuid = %(t)s ORDER BY r.id",
            t=thread,
        )

    def messages(self, thread: str) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT *, CASE kind WHEN 'reply' THEN 'assistant' ELSE 'user' END AS role FROM message"
            " WHERE thread_uuid = %(t)s AND kind IN ('user', 'reply') ORDER BY seq",
            t=thread,
        )

    def events(self, run: str, *types: str) -> list[dict[str, Any]]:
        rows = self.rows(
            "SELECT seq, type, depth, data FROM run_event WHERE run_uuid = %(r)s ORDER BY seq",
            r=run,
        )
        return [r for r in rows if not types or r["type"] in types]

    def pending(self, thread: str) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT status, content FROM pending_input WHERE thread_uuid = %(t)s ORDER BY id",
            t=thread,
        )

    def approvals(self, run: str) -> list[dict[str, Any]]:
        return self.rows("SELECT * FROM approval WHERE run_uuid = %(r)s ORDER BY id", r=run)

    def shared(self, data_id: str, who: str) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT a.level, a.source, (SELECT array_agg(e.detail ->> 'operator' ORDER BY e.id)"
            "   FROM uc_audit_event e WHERE e.action = 'data_acl.api_write'"
            "   AND e.target_uuid = o.uuid) AS operators"
            " FROM uc_data_acl a JOIN uc_data_object o ON o.uuid = a.data_object_uuid"
            " WHERE o.data_id = %(d)s AND a.user_uuid = %(u)s",
            "atlas_usercenter",
            d=data_id,
            u=self[who].id,
        )

    def task(
        self, who: str, agent: Agent, what: str, instructions: str, in_min: int = 720, **more: Any
    ) -> str:
        daily = {"kind": "calendar", "at": [clock(in_min)], "weekdays": [1, 2, 3, 4, 5, 6, 7]}
        body = {
            "name": self.named(what),
            "agent_id": agent.id,
            "instructions": instructions,
            "time": daily,
            "timezone": ZONE,
            **more,
        }
        return self.api(who).post(TASKS, body)["id"]

    def without_tasks(self, who: str) -> None:
        api = self.api(who)
        while kept := api.get(TASKS, size=100)["data"]:
            for one in kept:
                api.delete(f"{TASKS}/{one['id']}")
        api.post(f"{NOTICES}/read", {})

    def fires(self, task: str) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT * FROM scheduled_task_fire WHERE task_uuid = %(t)s ORDER BY id", t=task
        )

    def fired(self, task: str, count: int = 1, limit_s: float = ANSWER_LIMIT_S) -> dict[str, Any]:
        def ended() -> bool:
            found = self.fires(task)
            return len(found) >= count and found[count - 1]["status"] in FIRE_ENDED

        until(ended, limit_s, 2)
        return self.fires(task)[count - 1]

    def notices(self, task: str) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT n.* FROM notification n JOIN scheduled_task_fire f"
            " ON f.fire_uuid = n.source_uuid WHERE f.task_uuid = %(t)s ORDER BY n.id",
            t=task,
        )

    def files(self, who: str, thread: str) -> dict[str, dict[str, Any]]:
        listed = self.api(who).get(f"{ATLAS}/threads/{thread}/files")
        return {f["path"].lstrip("/"): f for f in listed.get("data", listed.get("files", []))}


def clock(in_min: int) -> str:
    return f"{datetime.now(ZoneInfo(ZONE)) + timedelta(minutes=in_min):%H:%M}"


def body_text(message: dict[str, Any]) -> str:
    content = message["content"]
    blocks = json.loads(content) if isinstance(content, str) else content
    return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")


@pytest.fixture
def lab(
    config: Config,
    api_as: Callable[[Company, str], Api],
    db: Database,
    case_id: str,
    tmp_path: Path,
) -> Lab:
    base = settle(config, os.environ.get("ITEST_COMPANY", "agent"), PEOPLE, ADMIN)
    people = {who: base.people[who] for who in (ADMIN, *PEOPLE)}
    copy = Company(base.id, base.code, base.name, str(tmp_path / "company.json"), people)
    mark = f"{case_id.replace('-', '')}{time.strftime('%H%M%S')}"
    return Lab(config, copy, api_as(base, ADMIN), ADMIN, mark, db, "atlas", sign_in=api_as)


@pytest.fixture
def ui(lab: Lab, page_as: Callable[[Company, str, str], Page]) -> Callable[[str, str], Page]:
    return lambda who, path: page_as(lab.company, who, f"{UI}{path}")


FAKE_TOOLS = "http://127.0.0.1:8080"


@dataclass
class Outside:
    lab: Lab

    @property
    def url(self) -> str:
        return self.lab.config.tools_url

    @property
    def token(self) -> str:
        return self.lab.config.tools_token

    def draft(
        self, what: str, path: str = "/mcp", kind: str = "mcp", **known: Any
    ) -> dict[str, Any]:
        credential = {"type": "bearer", "secret": self.token}
        where = {"kind": kind, "address": f"{self.url}{path}", "credential": credential}
        made = self.lab.admin.post(f"{MCP}/services", where)
        about = {
            "name": self.lab.slug()[:24],
            "display_name": self.lab.named(what),
            "description": what,
        }
        return self.lab.admin.patch(f"{MCP}/services/{made['name']}", about | known)

    def enable(self, name: str, *members: dict[str, Any]) -> None:
        api, service = self.lab.admin, f"{MCP}/services/{name}"
        if members:
            self.let(name, *members)
        else:
            api.put(f"{service}/scope", {"everyone": True})
        api.post(f"{service}/enable")

    def let(self, name: str, *members: dict[str, Any]) -> None:
        self.lab.admin.put(f"{MCP}/services/{name}/scope/members", {"members": list(members)})

    def only(self, name: str, *members: dict[str, Any]) -> None:
        self.let(name, *members)
        self.lab.admin.put(f"{MCP}/services/{name}/scope", {"everyone": False})

    def service(
        self, what: str, path: str = "/mcp", members: tuple[dict[str, Any], ...] = (), **known: Any
    ) -> str:
        name = self.draft(what, path, **known)["name"]
        self.enable(name, *members)
        return name

    def person(self, who: str, *tools: str) -> dict[str, Any]:
        chosen = list(tools) or None
        return {"kind": "person", "id": self.lab[who].id, "name": who, "tools": chosen}

    def agent(self, agent: Agent, *tools: str) -> dict[str, Any]:
        chosen = list(tools) or None
        return {"kind": "agent", "id": agent.id, "name": agent.name, "tools": chosen}

    def rpc(
        self, service: str, secret: str, method: str, params: Any = None, **headers: str
    ) -> httpx.Response:
        return httpx.post(
            f"{self.lab.config.base_url}/mcp/mcp/{service}",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
            headers={
                "Authorization": f"Bearer {secret}",
                "Accept": "application/json, text/event-stream",
                **headers,
            },
            timeout=60,
            trust_env=False,
        )

    def called(self, service: str, tool: str, secret: str, given: dict[str, Any]) -> bool:
        params = {"name": tool, "arguments": given}
        answer = self.rpc(service, secret, "tools/call", params)
        if answer.status_code != httpx.codes.OK:
            return False
        result = answer.json().get("result")
        return result is not None and not result.get("isError")

    def change(self, box: str, **state: Any) -> None:
        head = {"authorization": f"Bearer {self.token}"}
        answer = post_inside(self.lab.config, f"{FAKE_TOOLS}/set/{box}", state, head)
        assert answer.status == 200, answer


@pytest.fixture
def outside(lab: Lab) -> Outside:
    if not lab.config.tools_url:
        pytest.skip("没有假的外部服务")
    return Outside(lab)


@dataclass(frozen=True)
class Catalog:
    service: str
    order_tool: str
    tools: tuple[str, ...]


MANY_TOOLS = 34
GATEWAY_LAG_S = 90


@pytest.fixture
def catalog(lab: Lab, outside: Outside) -> Iterator[Catalog]:
    about = "订单和各部门的登记表"
    made = outside.draft("订单服务", "/openapi.json", "rest", description=about)
    service = f"{MCP}/services/{made['name']}"
    (order,) = [t["name"] for t in made["tools"] if t["effect"] == "read"]
    others = [t["name"] for t in made["tools"] if t["name"] != order]
    lab.admin.post(f"{service}/tools/status", {"tools": others, "active": False})
    forms = [f"form_{n:02d}" for n in range(1, MANY_TOOLS)]
    for n, form in enumerate(forms, 1):
        about = f"按编号查第 {n} 号登记表的内容，只在用户说出「{n} 号登记表」时用"
        where = {"method": "GET", "path": f"/forms/{n}"}
        lab.admin.post(f"{service}/tools", {"name": form, "description": about, "mapping": where})
    outside.enable(made["name"])
    listed = tuple(f"mcp:{made['name']}:{one}" for one in (order, *forms))

    def offered() -> bool:
        found = lab.api(BUILDER).get(f"{ATLAS}/tools")["data"]
        return set(listed) <= {t["name"] for t in found}

    until(offered, GATEWAY_LAG_S, 3)
    yield Catalog(made["name"], order, listed)
    lab.admin.post(f"{service}/disable")


def goto(lab: Lab, page: Page, path: str) -> None:
    page.goto(f"{lab.config.base_url}{UI}{path}")


@dataclass
class Gateway:
    lab: Lab
    url: str
    key: str

    def account(self, what: str, secret: str, url: str = "") -> str:
        body = {
            "name": self.lab.named(what),
            "provider": "custom_anthropic",
            "endpoints": {"anthropic": url or self.url},
            "secret": secret,
        }
        return self.lab.admin.post("/model/api/v1/accounts", body)["id"]

    def model(self, what: str, secret: str, url: str = "") -> str:
        name = f"{self.lab.slug()}-m"
        caps = {"tools": True, "vision": False, "context_window": 32768, "max_output": 4096}
        route = {
            "account_id": self.account(what, secret, url),
            "upstream_model": self.lab.config.chat_model,
        }
        body = {
            "name": name,
            "display_name": name,
            "visibility": "public",
            "caps": caps,
            "routes": [route],
        }
        self.lab.admin.post("/model/api/v1/models", body)
        return name

    def allow(self, agent: Agent, models: list[str]) -> None:
        for key in self.lab.admin.get(
            "/model/api/v1/keys", key_type="client", q=agent.name, limit=20
        )["data"]:
            self.lab.admin.put(f"/model/api/v1/keys/{key['id']}", {"models": models})


@pytest.fixture
def gateway(lab: Lab) -> Gateway:
    url = lab.admin.get("/model/api/v1/me")["gateway_url"].rstrip("/")
    body = {"label": lab.named("转接"), "models": [lab.config.chat_model]}
    return Gateway(lab, url, lab.admin.post("/model/api/v1/keys/me", body)["secret"])


class Chat:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.box = page.get_by_label("消息输入框")
        composer = page.locator("[class*='composerInner']")
        self.send_button = composer.get_by_role("button", name="发送", exact=True)
        self.stop_button = page.get_by_role("button", name="停止", exact=True)
        self.mine = page.locator("[class*='userMsg']")
        self.answers = page.locator(
            "[class*='prose']:not([class*='proseAside']):not([class*='chat_approval__'] *)"
        )
        self.steps = page.locator("[class*='stepsHead']")
        self.approvals = page.locator("[class*='chat_approval__']")
        self.queue = page.get_by_role("group", name="待处理的消息")

    def send(self, text: str) -> None:
        before = self.page.url
        self.box.fill(text)
        self.send_button.click()
        if "/chat/" not in before:
            self.page.wait_for_url(re.compile(r"/chat/[0-9a-f-]{36}"))

    def wait_answered(self, count: int = 1, limit_s: float = ANSWER_LIMIT_S) -> None:
        deadline = time.monotonic() + limit_s
        idle_since = None
        while time.monotonic() < deadline:
            busy = self.stop_button.count() > 0
            if not busy and self.answers.count() >= count:
                break
            idle_since = None if busy else idle_since or time.monotonic()
            if idle_since and time.monotonic() - idle_since > IDLE_LIMIT_S:
                pytest.fail("这一轮已经结束，但是页面上没有回答")
            self.page.wait_for_timeout(500)
        expect(self.answers).to_have_count(count)
        expect(self.stop_button).to_have_count(0)
        expect(self.send_button).to_be_visible()

    def ask(self, text: str, count: int = 1, limit_s: float = ANSWER_LIMIT_S) -> str:
        self.send(text)
        self.wait_answered(count, limit_s)
        return self.answers.last.inner_text().strip()

    @property
    def thread(self) -> str:
        found = re.search(r"/chat/([0-9a-f-]{36})", self.page.url)
        assert found, self.page.url
        return found.group(1)

    def queued(self, text: str) -> Locator:
        return self.queue.locator("[class*='queueItem']").filter(has_text=text)

    def open_steps(self) -> Locator:
        for head in self.steps.all():
            if head.get_attribute("aria-expanded") == "false":
                head.click()
        return self.page.locator("[class*='stepRow']")

    def files(self) -> Locator:
        self.page.get_by_role("button", name=re.compile("^文件")).click()
        drawer = self.page.locator(".ant-drawer-open").last
        expect(drawer).to_be_visible()
        return drawer

    def close_drawer(self) -> None:
        self.page.locator(".ant-drawer-open .ant-drawer-close").last.click()
        expect(self.page.locator(".ant-drawer-open")).to_have_count(0)

    def pick(self, label: str, option: str) -> None:
        self.page.get_by_role("button", name=label, exact=True).click()
        popup = self.page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
        popup.get_by_role("menuitem").filter(has_text=option).first.click()


def new_chat(lab: Lab, ui: Callable[[str, str], Page], who: str, agent: Agent) -> Chat:
    page = ui(who, f"/?agent={agent.id}")
    expect(page.get_by_role("button", name="选择智能体")).to_contain_text(
        agent.name, timeout=60_000
    )
    return Chat(page)


def history_item(page: Page, thread: str) -> Locator:
    return page.locator(f"a[href*='/chat/{thread}']")


def confirm(page: Page, ok: str) -> None:
    button(page.locator(".ant-modal-confirm").last, ok).click()
