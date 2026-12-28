from __future__ import annotations

import copy
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import button, toast
from atlas_itest.company import Company
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.kit import Kit, settle, until
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

ADMIN = "甲管理员"
LEAD = "甲团队管理员"
PM = "甲产品"
DEV = "甲开发"
VIEWER = "甲只读"
OUTSIDER = "甲外人"
OTHER_ADMIN = "乙管理员"
MEMBER_ROLES = {"atlas": "ATLAS_MEMBER", "teamflow": "TF_TEAM_MEMBER"}
PEOPLE = {
    LEAD: {"atlas": "ATLAS_BUILDER", "teamflow": "TF_TEAM_ADMIN"},
    PM: MEMBER_ROLES,
    DEV: MEMBER_ROLES,
    VIEWER: MEMBER_ROLES,
    OUTSIDER: MEMBER_ROLES,
}
API = "/teamflow/api/v1"
ATLAS = "/atlas/v1"
UI = "/teamflow-ui"
STEP_LIMIT_S = 420
FIRST = "需求整理"
SECOND = "开发方案"
WORKER = (
    "你是测试助手，严格按收到的工作说明做：用文件工具把文件写到说明要求的文件夹里；"
    "不多做一步，不提问，不检查，不解释；写完按说明只回复一句话。"
)
DONE = ("succeeded", "failed", "cancelled", "interrupted")


@dataclass(frozen=True)
class Agent:
    id: str
    name: str


@dataclass(frozen=True)
class Setup:
    team: str
    template: str
    project: str
    pm_agent: Agent
    dev_agent: Agent


def step(name: str, role: str, reviewers: list[str], text: str, **more: Any) -> dict[str, Any]:
    exit_by = {"roles": reviewers, "rule": more.pop("rule", "any")}
    base = {"name": name, "instructions": text, "exec_role": role, "admit": None, "exit": exit_by}
    return {**base, **more}


def write(file: str, content: str, reply: str) -> str:
    return f"写一个文件 {file}，内容是「{content}」，然后只回复「{reply}」。"


STANDARD: dict[str, Any] = {
    "roles": {"pm": "产品", "dev": "开发"},
    "flow": [{"type": "node", "id": "n1"}, {"type": "node", "id": "n2"}],
    "nodes": {
        "n1": step(FIRST, "pm", ["dev"], write("需求.md", "登录要支持扫码", "需求整理好了")),
        "n2": step(
            SECOND,
            "dev",
            ["pm"],
            "先读上一步交付的 需求.md。" + write("方案.md", "按需求做扫码登录", "方案写好了"),
            admit={"roles": ["dev"], "rule": "any"},
        ),
    },
    "form": {"fields": [], "rules": []},
}


@dataclass
class Lab(Kit):
    sign_in: Callable[[Company, str], Api] | None = None

    def api(self, who: str) -> Api:
        assert self.sign_in is not None
        return self.sign_in(self.company, who)

    def worker(
        self, what: str, prompt: str = WORKER, owner: str = LEAD, mode: str = "auto"
    ) -> Agent:
        api, name = self.api(owner), self.named(what)
        self._count += 1
        spec = {
            "system_prompt": prompt,
            "model": {"model": self.config.chat_model, "max_output_tokens": 4096},
            "tool_names": ["filesystem"],
            "approval": {"default_mode": mode, "allowed_modes": ["plan", "manual", "auto"]},
        }
        body = {
            "slug": f"t{self.mark.lower()}-{self._count}",
            "name": name,
            "spec": spec,
            "auth_subject": "agent",
        }
        made = api.post(f"{ATLAS}/agents", body)
        if made["status"] == "draft":
            api.post(f"{ATLAS}/agents/{made['id']}/publish", {"note": "初版"})
        return Agent(made["id"], name)

    def team(self, what: str = "研发一部", **levels: str) -> str:
        members = levels or {PM: "WRITE", DEV: "WRITE", VIEWER: "READ"}
        subjects = [{"id": self[who].id, "level": level} for who, level in members.items()]
        body = {"name": self.named(what), "members": subjects}
        return self.api(LEAD).post(f"{API}/teams", body)["id"]

    def template(
        self, team: str, structure: dict[str, Any] | None = None, what: str = "标准流程"
    ) -> str:
        api = self.api(LEAD)
        made = api.post(f"{API}/teams/{team}/templates", {"name": self.named(what)})
        self.publish(made["id"], structure or STANDARD)
        return made["id"]

    def publish(self, template: str, structure: dict[str, Any]) -> None:
        api = self.api(LEAD)
        rev = api.get(f"{API}/templates/{template}")["draft"]["rev"]
        body = {"structure": copy.deepcopy(structure), "rev": rev}
        api.put(f"{API}/templates/{template}/draft", body)
        api.post(f"{API}/templates/{template}/publish", {"note": "测试"})

    def project(self, team: str, what: str = "项目") -> str:
        body = {"name": self.named(what)}
        return self.api(LEAD).post(f"{API}/teams/{team}/projects", body)["id"]

    def hire(self, team: str, *agents: Agent) -> list[str]:
        api, path = self.api(LEAD), f"{API}/teams/{team}/agents"
        return [api.post(path, {"atlas_agent_id": each.id})["id"] for each in agents]

    def bind(self, project: str, template: str, **roles: tuple[list[str], str | None]) -> None:
        self.api(LEAD).post(f"{API}/projects/{project}/templates", {"template_id": template})
        for key, (people, agent) in roles.items():
            self.assign(project, template, key, people, agent)

    def assign(
        self, project: str, template: str, role: str, people: list[str], agent: str | None = None
    ) -> None:
        body = {"members": [self[who].id for who in people], "agent": agent}
        path = f"{API}/projects/{project}/templates/{template}/roles/{role}"
        self.api(LEAD).put(path, body)

    def setup(
        self,
        structure: dict[str, Any] | None = None,
        prompt: str = WORKER,
        mode: str = "auto",
    ) -> Setup:
        one = self.worker("产品助手", prompt, mode=mode)
        two = self.worker("开发助手", prompt, mode=mode)
        team = self.team()
        first, second = self.hire(team, one, two)
        template, project = self.template(team, structure), self.project(team)
        self.bind(project, template, pm=([PM], first), dev=([DEV], second))
        return Setup(team, template, project, one, two)

    def start(self, made: Setup, title: str = "流程", who: str = PM, **form: Any) -> str:
        body = {"template_id": made.template, "title": self.named(title), "form": form}
        return self.api(who).post(f"{API}/projects/{made.project}/processes", body)["id"]

    def process(self, flow: str) -> dict[str, Any]:
        return self.api(LEAD).get(f"{API}/processes/{flow}")

    def node(self, flow: str, node: str) -> dict[str, Any]:
        return next(n for n in self.process(flow)["nodes"] if n["id"] == node)

    def begin(self, flow: str, node: str = "n1", who: str = PM) -> None:
        self.api(who).post(f"{API}/processes/{flow}/nodes/{node}/begin")

    def submit(self, flow: str, node: str, who: str, *paths: str) -> None:
        body = {"paths": list(paths)}
        self.api(who).post(f"{API}/processes/{flow}/nodes/{node}/submissions", body)

    def vote(self, flow: str, node: str, who: str, decision: str = "approve", **more: Any) -> None:
        body = {"decision": decision, **more}
        self.api(who).post(f"{API}/processes/{flow}/nodes/{node}/votes", body)

    def upload(self, flow: str, path: str, content: bytes, who: str = PM) -> None:
        url = f"{API}/processes/{flow}/space"
        self.api(who).call("PUT", url, params={"path": path}, content=content)

    def files(self, flow: str, folder: str, who: str = LEAD) -> list[str]:
        found = self.api(who).get(f"{API}/processes/{flow}/space", dir=folder)
        return sorted(e["name"] for e in found["entries"])

    def runs(self, flow: str, node: str) -> list[dict[str, Any]]:
        thread = self.node(flow, node)["session"]["thread_id"]
        if not thread:
            return []
        return self.rows(
            "SELECT r.*, r.run_uuid::text AS uuid FROM run r"
            " WHERE thread_uuid = %(t)s AND depth = 0 ORDER BY r.id",
            "atlas",
            t=thread,
        )

    def worked(self, flow: str, node: str, times: int = 1) -> list[dict[str, Any]]:
        def finished() -> bool:
            runs = self.runs(flow, node)
            return len(runs) >= times and all(r["status"] in DONE for r in runs)

        until(finished, STEP_LIMIT_S, 3)
        runs = self.runs(flow, node)
        assert runs[-1]["status"] == "succeeded", runs[-1]
        return runs

    def deliver(self, flow: str, node: str, who: str, file: str) -> None:
        name = self.node(flow, node)["name"]
        self.upload(flow, f"{name}/{file}", f"{file} 的内容\n".encode(), who)
        self.submit(flow, node, who, f"{name}/{file}")

    def table(self, name: str, flow: str, order: str = "id") -> list[dict[str, Any]]:
        query = f"SELECT * FROM {name} WHERE process_uuid = %(p)s ORDER BY {order}"
        return self.rows(query, p=flow)

    def by_node(self, name: str, flow: str, node: str) -> list[dict[str, Any]]:
        return self.rows(
            f"SELECT x.* FROM {name} x JOIN tf_process_node n ON n.uuid = x.node_uuid"
            " WHERE n.process_uuid = %(p)s AND n.node_id = %(n)s ORDER BY x.id",
            p=flow,
            n=node,
        )

    def orders(self, flow: str) -> list[dict[str, Any]]:
        return self.rows(
            "SELECT i.*, n.node_id FROM tf_node_instruction i"
            " JOIN tf_node_session s ON s.uuid = i.session_uuid"
            " JOIN tf_process_node n ON n.uuid = s.node_uuid"
            " WHERE n.process_uuid = %(p)s ORDER BY i.id",
            p=flow,
        )


@pytest.fixture
def lab(
    config: Config,
    api_as: Callable[[Company, str], Api],
    db: Database,
    case_id: str,
    tmp_path: Path,
) -> Lab:
    base = settle(config, os.environ.get("ITEST_COMPANY", "flow"), PEOPLE, ADMIN)
    people = {who: base.people[who] for who in (ADMIN, *PEOPLE)}
    own = Company(base.id, base.code, base.name, str(tmp_path / "company.json"), people)
    mark = f"{case_id.replace('-', '')}{time.strftime('%H%M%S')}"
    return Lab(config, own, api_as(base, ADMIN), ADMIN, mark, db, "atlas_teamflow", sign_in=api_as)


@pytest.fixture
def ui(lab: Lab, page_as: Callable[[Company, str, str], Page]) -> Callable[[str, str], Page]:
    return lambda who, path: page_as(lab.company, who, f"{UI}{path}")


def goto(lab: Lab, page: Page, path: str) -> None:
    page.goto(f"{lab.config.base_url}{UI}{path}")


def drawer(page: Page) -> Locator:
    return page.locator(".ant-drawer-open .ant-drawer-content").last


def hand_in(page: Page) -> None:
    button(page.locator(".stephead"), "提交评审").click()
    button(drawer(page), "提交评审").click()
    toast(page, "已提交评审")


def decide(page: Page, choice: str, comment: str = "") -> None:
    card = page.locator(".reviewcard")
    card.locator(".radio-card").filter(has_text=re.compile(f"^{choice}")).click()
    if comment:
        card.locator("textarea").first.fill(comment)
    button(card, "提交结论").click()
    toast(page, "结论已提交")


def status(page: Page, text: str, limit_s: float = 30) -> None:
    head = page.locator(".stephead h2").locator("xpath=..")
    expect(head).to_contain_text(text, timeout=limit_s * 1000)


def answers(page: Page) -> Locator:
    return page.locator("[class*='prose']:not([class*='proseAside'])")


def part(page: Page, label: str) -> Locator:
    title = page.locator(".label").get_by_text(label, exact=True)
    return page.locator(".inspector .fld").filter(has=title)


def chip(page: Page, label: str, role: str) -> None:
    tag = part(page, label).locator(".ant-tag-checkable").filter(has_text=role)
    if "ant-tag-checkable-checked" not in (tag.get_attribute("class") or ""):
        tag.click()


def rename(page: Page, name: str) -> None:
    part(page, "名称").locator("input").fill(name)


def saved(page: Page) -> None:
    expect(page.locator(".edtop")).to_contain_text("已自动保存", timeout=15_000)
