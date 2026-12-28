# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx==0.28.1", "pyyaml==6.0.3"]
# ///
"""演示企业：装、删、删了重建。只调各平台的接口，内容在 content.yaml，用法见 README.md。

uv run --script deploy/demo/demo.py up        开通演示企业，放好内容
uv run --script deploy/demo/demo.py down      关闭演示企业，停用只读运营账号
uv run --script deploy/demo/demo.py rebuild   先 down 再 up
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import yaml

CONTENT = yaml.safe_load(Path(__file__).with_name("content.yaml").read_text(encoding="utf-8"))
UC = "/uc/api/v1"
OPS = "/opscenter/api"
ATLAS = "/atlas/v1"
KB = "/knowledge/v1"
FLOW = "/teamflow/api/v1"
REPORT = "/report/v1"
WAIT_S = 600
WORK_S = 900
ENDED = {"succeeded", "failed", "cancelled", "interrupted"}
OPS_ROLES = {"OPS_AUDITOR", "KMS_AUDITOR"}
OPS_HIDDEN = {"OpsAtlas"}


class Refused(RuntimeError):
    def __init__(self, method: str, path: str, response: httpx.Response) -> None:
        super().__init__(f"{method} {path} 返回 {response.status_code}：{response.text[:500]}")
        self.status = response.status_code


class Api:
    def __init__(self, base: str, tenant: str, account: str, password: str) -> None:
        self._base = base
        retry = httpx.HTTPTransport(retries=3)
        self._http = httpx.Client(base_url=base, timeout=120, transport=retry)
        self._login = {"tenant": tenant, "account": account, "password": password}
        self._sign_in()

    def _sign_in(self) -> None:
        path = f"{UC}/auth/login"
        self._http.cookies.clear()
        response = self._http.post(path, json=self._login, headers={"Origin": self._base})
        if response.is_error:
            raise Refused("POST", path, response)

    def _send(self, method: str, path: str, **kw: Any) -> httpx.Response:
        csrf = self._http.cookies.get("uc_csrf") or ""
        return self._http.request(
            method, path, headers={"Origin": self._base, "X-UC-CSRF": csrf}, **kw
        )

    def call(self, method: str, path: str, **kw: Any) -> Any:
        response = self._send(method, path, **kw)
        if response.status_code == httpx.codes.UNAUTHORIZED:
            self._sign_in()
            response = self._send(method, path, **kw)
        if response.is_error:
            raise Refused(method, path, response)
        return response.json() if response.content else None

    def get(self, path: str, /, **params: Any) -> Any:
        return self.call("GET", path, params=params)

    def post(self, path: str, body: Any = None) -> Any:
        return self.call("POST", path, json={} if body is None else body)

    def put(self, path: str, body: Any) -> Any:
        return self.call("PUT", path, json=body)


def within(seconds: int, done: Callable[[], bool]) -> bool:
    deadline = time.monotonic() + seconds
    while not done():
        if time.monotonic() > deadline:
            return False
        time.sleep(2)
    return True


def until(what: str, done: Callable[[], bool]) -> None:
    if not within(WAIT_S, done):
        raise TimeoutError(f"{what}：{WAIT_S} 秒还没好")


def say(text: str) -> None:
    print(text, flush=True)


class Platform:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.api = Api(args.base, args.tenant, args.account, args.admin_password)

    def company(self) -> dict[str, Any] | None:
        found = self.api.get(f"{OPS}/tenants", q=self.args.code, limit=200)["data"]
        alive = (t for t in found if t["code"] == self.args.code and t["status"] != "closed")
        return next(alive, None)

    def _wait(self, tenant: str, kind: str) -> None:
        last: dict[str, Any] = {}

        def done() -> bool:
            operations = self.api.get(f"{OPS}/tenants/{tenant}")["operations"]
            last.update(next(o for o in operations if o["kind"] == kind))
            return last["status"] != "RUNNING"

        until(f"企业 {kind}", done)
        if last["status"] != "DONE":
            raise RuntimeError(f"企业 {kind} 没有成功：{last}")

    def open(self) -> Api:
        apps = self.api.get(f"{OPS}/systems/usercenter/proxy/apps")
        wanted = [
            a["code"]
            for a in apps
            if a["status"] == "active" and not a["system_only"] and not a["is_builtin"]
        ]
        admin = {"account": "admin", "name": CONTENT["admin"], "email": "admin@example.com"}
        body = {
            "code": self.args.code,
            "name": CONTENT["company"],
            "admin": admin,
            "apps": wanted,
            "quotas": CONTENT["quotas"],
        }
        made = self.api.post(f"{OPS}/tenants", body)
        self._wait(made["tenant"]["id"], "OPEN")
        return activate(self.args, self.args.code, "admin", made["temp_password"])

    def close(self) -> bool:
        company = self.company()
        if company is None:
            return False
        path = f"{OPS}/tenants/{company['id']}"
        if company["status"] == "active":
            self.api.post(f"{path}/suspend", {"reason": "演示企业重建"})
            self._wait(company["id"], "SUSPEND")
        self.api.post(f"{path}/close", {"confirm_code": company["code"]})
        self._wait(company["id"], "CLOSE")
        return True

    def viewer(self) -> dict[str, Any] | None:
        account = self.args.viewer
        found = self.api.get(f"{UC}/users", q=account)["items"]
        return next((u for u in found if u["account"] == account), None)

    def open_viewer(self) -> None:
        user = self.viewer()
        if user is None:
            profile = {
                "name": CONTENT["viewer"],
                "account": self.args.viewer,
                "email": "demo@example.com",
                "dept_id": root_dept(self.api)["id"],
            }
            made = self.api.post(f"{UC}/users", profile)
            user, temp = made["user"], made["temp_password"]
        else:
            if user["status"] == "disabled":
                self.api.post(f"{UC}/users/{user['id']}/enable")
            temp = self.api.post(f"{UC}/users/{user['id']}/reset-password")["temp_password"]
        activate(self.args, self.args.tenant, self.args.viewer, temp)
        subject = {"type": "user", "id": user["id"]}
        grant_roles(self.api, subject, lambda role: role in OPS_ROLES)
        grant_types(
            self.api,
            subject,
            "READ",
            lambda code: code.startswith(("Ops", "Kms")) and code not in OPS_HIDDEN,
        )

    def close_viewer(self) -> None:
        user = self.viewer()
        if user is not None and user["status"] != "disabled":
            self.api.post(f"{UC}/users/{user['id']}/disable", {"reason": "演示环境已关闭"})


def activate(args: argparse.Namespace, tenant: str, account: str, temp: str) -> Api:
    api = Api(args.base, tenant, account, temp)
    api.post(f"{UC}/auth/password", {"old_password": temp, "new_password": args.demo_password})
    return Api(args.base, tenant, account, args.demo_password)


def root_dept(api: Api) -> dict[str, Any]:
    return next(d for d in api.get(f"{UC}/depts/tree") if not d["parent_id"])


def once(api: Api, path: str, body: Any) -> None:
    try:
        api.post(path, body)
    except Refused as refused:
        if refused.status != httpx.codes.CONFLICT:
            raise


def grant_roles(api: Api, subject: dict[str, str], wanted: Callable[[str], bool]) -> None:
    roles = [r["id"] for g in api.get(f"{UC}/roles") for r in g["roles"] if wanted(r["code"])]
    body = {"kind": "role", "target_ids": roles, "subjects": [subject], "include_sub": True}
    once(api, f"{UC}/grants", body)


def grant_types(
    api: Api, subject: dict[str, str], level: str, wanted: Callable[[str], bool]
) -> None:
    for kind in api.get(f"{UC}/data-types"):
        if wanted(kind["code"]):
            body = {"level": level, "subjects": [subject], "include_sub": True}
            once(api, f"{UC}/data-types/{kind['id']}/acl", body)


class Seeder:
    def __init__(self, args: argparse.Namespace, api: Api) -> None:
        self.args = args
        self.api = api
        self.root = root_dept(api)["id"]
        self.guests: list[str] = []
        self.set_id = ""
        self.agents: dict[str, str] = {}
        self.finishing = ""

    def person(self, name: str, account: str, dept: str) -> tuple[str, str]:
        body = {
            "name": name,
            "account": account,
            "email": f"{account}@example.com",
            "dept_id": dept,
        }
        made = self.api.post(f"{UC}/users", body)
        return made["user"]["id"], made["temp_password"]

    def people(self) -> None:
        for dept, names in CONTENT["depts"].items():
            made = self.api.post(f"{UC}/depts", {"name": dept, "parent_id": self.root})
            for account, name in names.items():
                self.person(name, account, made["id"])
        with ThreadPoolExecutor(5) as pool:
            self.guests = list(pool.map(self._guest, range(1, CONTENT["guests"] + 1)))

    def _guest(self, n: int) -> str:
        account = f"guest{n:02d}"
        uid, temp = self.person(f"体验用户 {n:02d}", account, self.root)
        activate(self.args, self.args.code, account, temp)
        return uid

    def access(self) -> None:
        subject = {"type": "dept", "id": self.root}
        grant_roles(self.api, subject, lambda _role: True)
        grant_types(self.api, subject, "OWNER", lambda _code: True)

    def knowledge(self) -> None:
        spec = CONTENT["knowledge"]
        shelf = {"name": spec["set"], "description": spec["description"]}
        self.set_id = self.api.post(f"{KB}/knowledge-sets", shelf)["id"]
        base = {
            "name": spec["base"],
            "description": spec["description"],
            "set_id": self.set_id,
            "visibility": "public",
            "doc_form": "hierarchical_model",
        }
        made = self.api.post(f"{KB}/datasets", base)["id"]
        files = [("files", (name, text.encode())) for name, text in spec["docs"].items()]
        self.api.call(
            "POST",
            f"{KB}/datasets/{made}/documents",
            files=files,
            data={"doc_form": "hierarchical_model", "process_rule": '{"mode": "hierarchical"}'},
        )

    def model(self) -> str:
        listed = self.api.get(f"{ATLAS}/agents")
        rows = listed if isinstance(listed, list) else listed["data"]
        general = next((a for a in rows if a["slug"] == "general"), None)
        if general is None:
            raise RuntimeError("没有通用助手：先在模型市场上架一个对话模型，并设为新企业默认提供")
        return self.api.get(f"{ATLAS}/agents/{general['id']}")["spec"]["model"]["model"]

    def employees(self) -> None:
        model = self.model()
        for slug, each in CONTENT["agents"].items():
            spec = {
                "system_prompt": each["prompt"],
                "model": {"model": model},
                "tool_names": each["tools"],
                "approval": {"default_mode": "auto"},
                "suggested_questions": each["questions"],
            }
            body = {
                "slug": slug,
                "name": each["name"],
                "description": each["description"],
                "spec": spec,
                "auth_subject": "agent",
            }
            made = self.api.post(f"{ATLAS}/agents", body)
            if made["status"] == "draft":
                self.api.post(f"{ATLAS}/agents/{made['id']}/publish", {"note": "初版"})
            path = f"{ATLAS}/agents/{made['id']}"
            spec["knowledge"] = {"set_ids": [self.set_id]}
            self.api.call("PATCH", path, json={"spec": spec})
            readers = {"level": "READ", "subjects": [{"type": "dept", "id": self.root}]}
            self.api.post(f"{path}/grants", readers)
            self.agents[slug] = made["id"]

    def flow(self) -> None:
        spec = CONTENT["flow"]
        members = [{"id": uid, "level": "OWNER"} for uid in self.guests]
        team = self.api.post(f"{FLOW}/teams", {"name": spec["team"], "members": members})["id"]
        template = self._template(team)
        hired = {
            role: self.api.post(f"{FLOW}/teams/{team}/agents", {"atlas_agent_id": agent})["id"]
            for role, agent in self.agents.items()
        }
        me = self.api.get(f"{UC}/auth/me")["user"]["id"]
        for name, each in spec["projects"].items():
            project = self.api.post(f"{FLOW}/teams/{team}/projects", {"name": name})["id"]
            self.api.post(f"{FLOW}/projects/{project}/templates", {"template_id": template})
            people = [me, *self.guests] if each["open"] else [me]
            for role in spec["roles"]:
                path = f"{FLOW}/projects/{project}/templates/{template}/roles/{role}"
                self.api.put(path, {"members": people, "agent": hired.get(role)})
            for title, detail in each["processes"].items():
                body = {"template_id": template, "title": title, "form": {spec["detail"]: detail}}
                made = self.api.post(f"{FLOW}/projects/{project}/processes", body)["id"]
                if title == spec["finish"]:
                    self.finishing = made

    def _template(self, team: str) -> str:
        spec = CONTENT["flow"]
        template = self.api.post(f"{FLOW}/teams/{team}/templates", {"name": spec["name"]})["id"]
        nodes = {
            key: {
                "name": step["name"],
                "instructions": step["text"],
                "exec_role": step["role"],
                "admit": None,
                "exit": {"roles": ["owner"], "rule": "any"},
            }
            for key, step in spec["steps"].items()
        }
        detail = {
            "key": "detail",
            "label": spec["detail"],
            "type": "textarea",
            "max_length": 2000,
        }
        needed = {"stage": "start", "type": "required", "fields": ["detail"]}
        structure = {
            "roles": spec["roles"],
            "flow": [{"type": "node", "id": key} for key in nodes],
            "nodes": nodes,
            "form": {"fields": [detail], "rules": [needed]},
        }
        path = f"{FLOW}/templates/{template}"
        rev = self.api.get(path)["draft"]["rev"]
        self.api.put(f"{path}/draft", {"structure": structure, "rev": rev})
        self.api.post(f"{path}/publish", {"note": "初版"})
        return template

    def finish(self) -> None:
        path = f"{FLOW}/processes/{self.finishing}"
        steps = CONTENT["flow"]["steps"]
        self.api.post(f"{path}/nodes/{next(iter(steps))}/begin")
        for key, step in steps.items():
            until(f"「{step['name']}」开始", lambda k=key: self._run(path, k) is not None)
            within(WORK_S, lambda k=key: self._settled(path, k))
            files = self._files(path, step["name"])
            say(f"  {step['name']}：{'数字员工写好了' if files else '没写出来，用准备好的'}")
            if not files:
                files = [f"{step['name']}/{step['file']}"]
                content = step["result"].encode()
                self.api.call("PUT", f"{path}/space", params={"path": files[0]}, content=content)
            self.api.post(f"{path}/nodes/{key}/submissions", {"paths": files})
            self.api.post(f"{path}/nodes/{key}/votes", {"decision": "approve"})

    def _run(self, path: str, key: str) -> dict[str, Any] | None:
        node = next(n for n in self.api.get(path)["nodes"] if n["id"] == key)
        thread = (node["session"] or {}).get("thread_id")
        if node["status"] != "working" or not thread:
            return None
        return self.api.get(f"{ATLAS}/threads/{thread}")["last_run"]

    def _settled(self, path: str, key: str) -> bool:
        run = self._run(path, key)
        return run is not None and (run["status"] in ENDED or run["needs_approval"])

    def _files(self, path: str, folder: str) -> list[str]:
        try:
            entries = self.api.get(f"{path}/space", dir=folder)["entries"]
        except Refused as refused:
            if refused.status != httpx.codes.NOT_FOUND:
                raise
            return []
        return [e["path"] for e in entries if not e["is_dir"]]

    def report(self) -> None:
        spec = CONTENT["report"]
        found = self.api.get(f"{REPORT}/connections")
        source = next((c["conn_uuid"] for c in found if c["name"] == "平台数据"), None)
        if source is None:
            say("  没有装数据平台，跳过报表")
            return
        body = {
            "conn_uuid": source,
            "table": spec["table"],
            "name": spec["dataset"],
            "visibility": "public",
            "time_field": "biz_date",
            "time_grain": "day",
        }
        data = self.api.post(f"{REPORT}/datasets", body)
        metrics = {m["name"]: m["metric_uuid"] for m in data["metrics"]}
        board = self.api.post(f"{REPORT}/dashboards", {"name": spec["board"], "group": None})
        charts = [
            {
                "title": c["title"],
                "query": {
                    "dataset": data["dataset_uuid"],
                    "dims": [{"field": c["by"], "grain": "day" if c["by"] == "biz_date" else None}],
                    "metrics": [metrics[c["metric"]]],
                    "filters": [],
                    "sort": None,
                    "limit": 1000,
                    "top": None,
                },
                "view": {"type": c["type"], "options": {}, "metric_props": {}},
                "width": 6,
                "height": 270,
                "card_style": None,
            }
            for c in spec["charts"]
        ]
        doc = {
            "name": board["name"],
            "group": None,
            "description": None,
            "style": {},
            "charts": charts,
            "filters": [],
            "version": board["version"],
        }
        path = f"{REPORT}/dashboards/{board['dashboard_uuid']}"
        board = self.api.put(path, doc)
        self.api.post(f"{path}/publish", {"published": True, "version": board["version"]})


def up(args: argparse.Namespace) -> None:
    platform = Platform(args)
    if platform.company() is not None:
        raise SystemExit(f"企业 {args.code} 已经有了：要重来用 rebuild")
    say("开通企业")
    seeder = Seeder(args, platform.open())
    steps = {
        "同事和体验账号": seeder.people,
        "权限": seeder.access,
        "知识库": seeder.knowledge,
        "数字员工": seeder.employees,
        "流程": seeder.flow,
        "报表": seeder.report,
        "只读运营账号": platform.open_viewer,
        "数字员工走一遍流程": seeder.finish,
    }
    for name, step in steps.items():
        say(name)
        step()
    say(f"好了：企业代码 {args.code}，账号 guest01～guest{CONTENT['guests']:02d}")


def down(args: argparse.Namespace) -> None:
    platform = Platform(args)
    say("关闭企业" if platform.close() else f"没有企业 {args.code}")
    platform.close_viewer()


def rebuild(args: argparse.Namespace) -> None:
    down(args)
    up(args)


def main() -> None:
    env = os.environ.get
    parser = argparse.ArgumentParser(description="演示企业：装、删、删了重建")
    parser.add_argument("command", choices=("up", "down", "rebuild"))
    parser.add_argument("--base", default=env("DEMO_BASE_URL"), help="平台地址")
    parser.add_argument("--tenant", default=env("DEMO_ADMIN_TENANT", "default"), help="平台企业")
    parser.add_argument("--account", default=env("DEMO_ADMIN_ACCOUNT", "admin"))
    parser.add_argument("--code", default="demo", help="演示企业的企业代码")
    parser.add_argument("--viewer", default="demo.ops", help="平台企业里的只读运营账号")
    args = parser.parse_args()
    args.admin_password = env("DEMO_ADMIN_PASSWORD")
    args.demo_password = env("DEMO_PASSWORD")
    if not (args.base and args.admin_password and args.demo_password):
        raise SystemExit("先设 DEMO_BASE_URL、DEMO_ADMIN_PASSWORD、DEMO_PASSWORD，见 README.md")
    args.base = args.base.rstrip("/")
    {"up": up, "down": down, "rebuild": rebuild}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
