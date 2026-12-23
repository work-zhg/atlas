"""凭据管理：接口、库、一轮的下发（c4-model/agent/credentials/design-credentials.html）。

    我的凭据    五种类型的添加、占槽冲突、修改、停用、删除；别人看不到；接口里没有原文
    共享凭据    人人能看、settings:manage 才能改；我的凭据页标出被覆盖的
    数字员工    归智能体的所有者；左侧菜单、编辑页摘要、「使用共享凭据」开关；归档智能体时清掉
    主机信任    第一次用时记住（内置站点不连）、取不到就拒绝；复查不一致就暂停、确认后恢复
    一轮        for_turn：自己的覆盖共享的、三条路、打码、使用记录；Shell 沙箱第一次执行前写 HOME、
                命令环境、Credential Vault；ToolGovernor 和 CLI 翻译给工具输出打码

取主机公钥换成假的（不连网）；KMS 是 conftest 的 LocalKms；沙箱是 tests/opensandbox_fake.py。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.cli.translate.acp_v1 import CliUpdateTranslator
from atlas_agent.config import get_settings
from atlas_agent.credentials.delivery import CredentialDelivery, UsageLog
from atlas_agent.credentials.delivery.mask import REDACTED, SecretMask
from atlas_agent.credentials.kinds import KeyPairGenerator
from atlas_agent.credentials.sites.scanner import HostKeyScanner
from atlas_agent.credentials.sites.service import recheck_hosts
from atlas_agent.credentials.sites.values import HostKeys, HostUnreachable, SshEndpoint
from atlas_agent.db.models import Credential, CredentialEvent, CredentialUsage, Thread
from atlas_agent.db.session import fetch_one, get_engine, get_sessionmaker
from atlas_agent.main import create_app
from atlas_agent.redisx import make_redis
from atlas_agent.sandbox.exec import PollingPolicy, ShellSandbox
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import SandboxSpec
from atlas_engine.kernel.middleware.limits import ToolGovernorMiddleware
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx import ASGITransport
from langchain_core.messages import ToolMessage
from sqlalchemy import event, select

from tests.fake_uc import FakeUC
from tests.opensandbox_fake import FakeOpenSandbox
from tests.sandbox_env import component, new_workspace

HOST = "git.corp.example"


def B(name: str) -> dict[str, str]:
    """常见站点。"""
    return {"source": "builtin", "ref": name}


def H(text: str) -> dict[str, str]:
    """用户填的其他地址。"""
    return {"source": "custom", "ref": text}


def _refs(sites: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{"source": s["source"], "ref": s["ref"]} for s in sites]


SPEC = {"system_prompt": "p", "model": {"model": "claude-opus-5"}, "tool_names": []}


def _host_line(host: str = HOST) -> str:
    pub = (
        Ed25519PrivateKey.generate()
        .public_key()
        .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        .decode()
    )
    return f"{host} {pub}"


class FakeScanner:
    """主机 → known_hosts 行；没登记的主机连不上。可以中途换钥匙（模拟重装 / 冒充）。"""

    def __init__(self) -> None:
        self.hosts: dict[str, list[str]] = {}
        self.calls: list[tuple[str, bool]] = []

    async def scan(self, endpoint: SshEndpoint, *, allow_private: bool = False) -> HostKeys:
        self.calls.append((str(endpoint), allow_private))
        lines = self.hosts.get(endpoint.known_hosts_name)
        if not lines:
            raise HostUnreachable(f"连不上 {endpoint}")
        return HostKeys.of(endpoint, lines)


@pytest.fixture
def scanner(monkeypatch: pytest.MonkeyPatch) -> FakeScanner:
    fake = FakeScanner()
    fake.hosts[HOST] = [_host_line()]
    monkeypatch.setattr(
        HostKeyScanner,
        "scan",
        lambda self, ep, *, allow_private=False: fake.scan(ep, allow_private=allow_private),
    )
    return fake


@pytest.fixture
async def app(clean_db: None) -> AsyncIterator[Any]:
    yield create_app()


def _client(app: Any, uid: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://t",
        headers={"X-Uid": uid, "X-Caller-App": "gateway"},
    )


def _pem() -> str:
    return KeyPairGenerator().generate("zhou@mac").unlocked().get_secret_value()


async def _add(c: httpx.AsyncClient, owner: str = "me", **body: Any) -> httpx.Response:
    return await c.post(f"/v1/credentials?owner={owner}", json=body)


# ══════════════════════════════════════════ 我的凭据


async def test_my_credentials_lifecycle(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use"])
    zhou = fake_user_center.add("zhou", ["chat:use"])
    async with _client(app, li) as c, _client(app, zhou) as other:
        # SSH：粘贴的私钥，用于 GitHub（内置，不连）和公司 GitLab（第一次用，连过去记住）
        pem = _pem()
        r = await _add(c, kind="ssh", private_key=pem, sites=[B("github"), H(HOST)])
        assert r.status_code == 201, r.text
        ssh = r.json()
        # 私钥里没有备注（cryptography 生成的不写）：名称按类型给
        assert ssh["name"] == "ED25519 密钥" and ssh["source"] == "import"
        assert _refs(ssh["sites"]) == [B("github"), H(HOST)]
        assert scanner.calls == [(HOST, False)], "内置站点不连；用户填的地址只连公网"
        assert "PRIVATE KEY" not in r.text and "kms:" not in r.text, "接口里没有原文、密文"
        # 同一个网站再加一把：占槽冲突，说出被谁占了
        dup = await _add(c, kind="ssh", generate=True, sites=[B("github")])
        assert dup.status_code == 409 and "ED25519 密钥" in dup.json()["error"]["message"]
        # 平台生成：公钥备注「Atlas · 名字」，可以更换
        gen = (await _add(c, kind="ssh", generate=True, sites=[B("gitlab")], name="专用")).json()
        assert gen["public_key"].endswith("Atlas · LI") and gen["source"] == "generate"
        rotated = (await c.post(f"/v1/credentials/{gen['id']}/rotate")).json()
        assert rotated["version"] == 2 and rotated["fingerprint"] != gen["fingerprint"]
        assert (await c.post(f"/v1/credentials/{ssh['id']}/rotate")).status_code == 409

        # 令牌、账号密码、环境变量、文件
        tok = await _add(
            c, kind="token", name="GitHub 令牌", sites=[B("github")], secret="ghp_0123456789abcd"
        )
        assert tok.status_code == 201 and tok.json()["tail"] == "abcd"
        pw = await _add(
            c,
            kind="password",
            name="Nexus",
            sites=[H("nexus.corp.example")],
            username="li",
            secret="p@ss",
        )
        assert pw.status_code == 201, pw.text
        env = (await _add(c, kind="env", name="GIT_AUTHOR_NAME", secret="李四")).json()
        assert env["value"] == "李四" and env["secret"] is False
        sec = (
            await _add(c, kind="env", name="SENTRY_AUTH_TOKEN", secret="sntrys_0123456789")
        ).json()
        assert sec["secret"] is True and sec["value"] is None and "sntrys" not in str(sec)
        f = (await _add(c, kind="file", name="~/.npmrc", secret="a=1\nb=2\n", note="私服")).json()
        assert f["path"] == "~/.npmrc" and f["lines"] == 2
        bad = await _add(c, kind="file", name="~/../etc/passwd", secret="x")
        assert bad.status_code == 400

        listed = (await c.get("/v1/credentials?owner=me")).json()
        assert listed["owner"]["kind"] == "me" and listed["owner"]["count"] == 7
        assert listed["shared"] == []

        # 修改：改名、改网站（重算槽）；原文不填 = 不改
        r = await c.patch(f"/v1/credentials/{tok.json()['id']}", json={"sites": [B("gitlab")]})
        assert r.status_code == 200 and _refs(r.json()["sites"]) == [B("gitlab")]
        assert r.json()["tail"] == "abcd" and r.json()["version"] == 1
        r = await c.patch(f"/v1/credentials/{env['id']}", json={"secret": "新名字"})
        assert r.json()["value"] == "新名字"
        # 停用 / 启用
        r = await c.patch(f"/v1/credentials/{f['id']}", json={"enabled": False})
        assert r.json()["enabled"] is False

        # 别人看不到、管不了
        assert (await other.get("/v1/credentials?owner=me")).json()["data"] == []
        assert (await other.get(f"/v1/credentials/{ssh['id']}")).status_code == 404
        assert (await other.delete(f"/v1/credentials/{ssh['id']}")).status_code == 404

        # 删除：操作记录留着（带指纹，出事时找得到该去吊销的那一份）
        assert (await c.delete(f"/v1/credentials/{ssh['id']}")).status_code == 204
        async with get_sessionmaker()() as s:
            events = (
                await s.scalars(
                    select(CredentialEvent).where(
                        CredentialEvent.credential_uuid == UUID(ssh["id"])
                    )
                )
            ).all()
        assert [e.kind for e in events] == ["created", "deleted"]
        assert ssh["fingerprint"] in events[-1].summary


async def test_inspect_ssh_recognizes_the_paste(app: Any, fake_user_center: FakeUC) -> None:
    li = fake_user_center.add("li", ["chat:use"])
    async with _client(app, li) as c:
        ok = await c.post("/v1/credentials/inspect-ssh", json={"private_key": _pem()})
        assert ok.status_code == 200 and ok.json()["key_type"] == "ED25519"
        pub = await c.post(
            "/v1/credentials/inspect-ssh",
            json={"private_key": ok.json()["public_key"]},
        )
        assert pub.status_code == 400 and "公钥" in pub.json()["error"]["message"]


# ══════════════════════════════════════════ 共享凭据


async def test_shared_credentials_are_read_by_all_and_managed_by_admins(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC
) -> None:
    admin = fake_user_center.add("admin", ["chat:use", "settings:manage"])
    zhou = fake_user_center.add("zhou", ["chat:use"])
    async with _client(app, admin) as a, _client(app, zhou) as z:
        email = (await _add(a, "shared", kind="env", name="GIT_AUTHOR_EMAIL", secret="ci@x")).json()
        pip = await _add(a, "shared", kind="env", name="PIP_INDEX_URL", secret="https://pypi.x")
        assert pip.status_code == 201
        denied = await _add(z, "shared", kind="env", name="X_Y", secret="v")
        assert denied.status_code == 403
        assert (await z.delete(f"/v1/credentials/{email['id']}")).status_code == 403
        # 人人能看（只读）；自己有同名的就标出被谁覆盖
        await _add(z, kind="env", name="GIT_AUTHOR_EMAIL", secret="zhou@x")
        mine = (await z.get("/v1/credentials?owner=me")).json()
        shared = {s["name"]: s for s in mine["shared"]}
        assert shared["GIT_AUTHOR_EMAIL"]["overridden_by"] == "GIT_AUTHOR_EMAIL"
        assert shared["PIP_INDEX_URL"]["overridden_by"] is None
        owners = (await z.get("/v1/credential-owners")).json()
        assert owners["shared"]["can_manage"] is False and owners["shared"]["count"] == 2
        assert owners["agents"] == []


# ══════════════════════════════════════════ 数字员工


async def _employee(c: httpx.AsyncClient) -> str:
    r = await c.post(
        "/v1/agents",
        json={
            "slug": f"a-{uuid4().hex[:8]}",
            "name": "代码审查助手",
            "spec": SPEC,
            "auth_subject": "agent",
        },
    )
    assert r.status_code == 201, r.text
    agent = r.json()["id"]
    assert (await c.post(f"/v1/agents/{agent}/status", json={"status": "enabled"})).is_success
    return str(agent)


async def test_digital_employee_credentials_belong_to_the_agent_owner(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC
) -> None:
    fake = fake_user_center
    li = fake.add("li", ["chat:use", "agent:create"])
    zhou = fake.add("zhou", ["chat:use"])
    async with _client(app, li) as c, _client(app, zhou) as user:
        agent = await _employee(c)
        fake.share("AtlasAgent", agent, zhou, "WRITE")
        owner = f"agent:{agent}"

        r = await _add(
            c, owner, kind="token", name="Sentry", sites=[H("sentry.x.example")], secret="s1"
        )
        assert r.status_code == 201, r.text
        # 能用、能改（WRITE）都不够：数字员工的凭据只有所有者能管
        assert (await user.get(f"/v1/credentials?owner={owner}")).status_code == 403
        assert (
            await user.patch(f"/v1/credentials/{r.json()['id']}", json={"enabled": False})
        ).status_code == 403
        # 我的凭据里没有它
        assert (await c.get("/v1/credentials?owner=me")).json()["data"] == []
        owners = (await c.get("/v1/credential-owners")).json()
        assert [(a["name"], a["count"], a["use_shared"]) for a in owners["agents"]] == [
            ("代码审查助手", 1, True)
        ]
        assert (await user.get("/v1/credential-owners")).json()["agents"] == []

        # 「使用共享凭据」开关；人没有这个开关
        r = await c.put(f"/v1/credentials/settings?owner={owner}", json={"use_shared": False})
        assert r.status_code == 200 and r.json()["use_shared"] is False
        assert (
            await c.put("/v1/credentials/settings?owner=me", json={"use_shared": False})
        ).status_code == 409

        # 编辑页摘要：看得到就能看；能不能设置看是不是所有者
        summary = (await user.get(f"/v1/agents/{agent}/credential-summary")).json()
        assert summary == {
            "acts_as_itself": True,
            "count": 1,
            "use_shared": False,
            "can_manage": False,
            "owner_ref": owner,
        }
        assert (await c.get(f"/v1/agents/{agent}/credential-summary")).json()["can_manage"]

        # 归档智能体：名下的凭据一并删掉，记录还在
        assert (await c.delete(f"/v1/agents/{agent}")).status_code == 200
        async with get_sessionmaker()() as s:
            assert (await s.scalars(select(Credential))).all() == []
            kinds = sorted(e.kind for e in (await s.scalars(select(CredentialEvent))).all())
        assert kinds == ["created", "deleted"]


async def test_owner_menu_does_not_query_per_employee(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use", "agent:create"])
    statements: list[str] = []

    def count(conn: Any, cur: Any, sql: str, *rest: Any) -> None:
        statements.append(sql)

    async with _client(app, li) as c:

        async def menu() -> tuple[list[dict[str, Any]], int]:
            statements.clear()
            event.listen(get_engine().sync_engine, "before_cursor_execute", count)
            try:
                r = await c.get("/v1/credential-owners")
            finally:
                event.remove(get_engine().sync_engine, "before_cursor_execute", count)
            assert r.status_code == 200, r.text
            return r.json()["agents"], len(statements)

        first = await _employee(c)
        _, one = await menu()
        await _employee(c)
        third = await _employee(c)
        assert (
            await c.put(f"/v1/credentials/settings?owner=agent:{third}", json={"use_shared": False})
        ).is_success
        assert (
            await _add(c, f"agent:{first}", kind="env", name="A_B", secret="v")
        ).status_code == 201
        rows, many = await menu()
        assert [(a["count"], a["use_shared"]) for a in rows] == [(1, True), (0, True), (0, False)]
        assert many == one, statements


# ══════════════════════════════════════════ 主机信任


async def test_ssh_hosts_are_remembered_rechecked_and_confirmed(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use"])
    async with _client(app, li) as c:
        # 连不上：拒绝添加，告诉用户检查地址
        r = await _add(c, kind="ssh", generate=True, sites=[H("nowhere.example")])
        assert r.status_code == 400 and r.json()["error"]["kind"] == "ssh_host_unreachable"
        # 同一台主机的另一个端口是另一台：各记各的
        scanner.hosts[f"[{HOST}]:2222"] = [_host_line(f"[{HOST}]:2222")]
        r = await _add(c, kind="ssh", generate=True, sites=[H(f"{HOST}:2222")], name="a")
        assert r.status_code == 201, r.text
        key = (await _add(c, kind="ssh", generate=True, sites=[H(HOST)], name="b")).json()
        site = key["sites"][0]
        assert site["changed"] is False and len(site["fingerprints"]) == 1
        # 用过的其他地址出现在可选网站里
        sites = _refs((await c.get("/v1/credential-sites")).json()["data"])
        assert sites[:3] == [B("github"), B("gitlab"), B("gitee")] and H(HOST) in sites

        # 服务器重装了（或者被冒充）：每天复查发现不一样，暂停、等人确认，不自动换
        scanner.hosts[HOST] = [_host_line()]
        checked, changed = await recheck_hosts(get_sessionmaker())
        assert (checked, changed) == (2, 1)
        site = (await c.get(f"/v1/credentials/{key['id']}")).json()["sites"][0]
        assert site["changed"] is True and site["pending"] != site["fingerprints"]

        r = await c.post(f"/v1/credential-sites/hosts/{HOST}/22/accept")
        assert r.status_code == 200, r.text
        site = (await c.get(f"/v1/credentials/{key['id']}")).json()["sites"][0]
        assert site["changed"] is False
        # 没有用于这台主机的密钥的人不能替别人确认
        other = fake_user_center.add("zhou", ["chat:use"])
        async with _client(app, other) as o:
            assert (await o.post(f"/v1/credential-sites/hosts/{HOST}/22/accept")).status_code == 404


# ══════════════════════════════════════════ 一轮：取、写、记


async def _thread(c: httpx.AsyncClient, *, agent_subject: str = "user") -> Thread:
    r = await c.post(
        "/v1/agents",
        json={
            "slug": f"a-{uuid4().hex[:8]}",
            "name": "助理",
            "spec": SPEC,
            "auth_subject": agent_subject,
        },
    )
    agent = r.json()["id"]
    assert (await c.post(f"/v1/agents/{agent}/status", json={"status": "enabled"})).is_success
    r = await c.post("/v1/threads", json={"agent_id": agent, "title": "t"})
    assert r.status_code == 201, r.text
    tid = UUID(r.json()["id"])
    async with get_sessionmaker()() as s:
        thread = await fetch_one(s, Thread, Thread.thread_uuid == tid)
    assert thread is not None
    return thread


async def test_usage_is_written_in_one_statement_and_throttled(clean_db: None) -> None:
    """一轮用到的凭据一条语句记完；一小时内再取不更新，过了一小时才更新。"""
    root = uuid4()
    items: list[Any] = [
        SimpleNamespace(credential=SimpleNamespace(credential_uuid=uuid4(), version=v))
        for v in (1, 2, 3)
    ]
    at = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)

    async def last() -> list[datetime]:
        async with get_sessionmaker()() as s:
            stmt = select(CredentialUsage.last_at).where(CredentialUsage.root_thread_uuid == root)
            return list(await s.scalars(stmt.order_by(CredentialUsage.version)))

    async def touch(used: list[Any], now: datetime) -> None:
        async with get_sessionmaker()() as s:
            await UsageLog(s).touch(used, root, now=now)
            await s.commit()

    await touch(items[:2], at)
    await touch(items, at + timedelta(minutes=30))
    assert await last() == [at, at, at + timedelta(minutes=30)]
    await touch([*items, items[0]], at + timedelta(minutes=60))
    hour = at + timedelta(minutes=60)
    assert await last() == [hour, hour, at + timedelta(minutes=30)]
    await touch([], at)


async def test_for_turn_merges_own_and_shared_and_records_usage(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC, local_kms: Any
) -> None:
    admin = fake_user_center.add("admin", ["chat:use", "settings:manage"])
    li = fake_user_center.add("li", ["chat:use", "agent:create"])
    async with _client(app, admin) as a, _client(app, li) as c:
        await _add(a, "shared", kind="env", name="GIT_AUTHOR_EMAIL", secret="ci@corp")
        await _add(
            a, "shared", kind="token", name="Nexus", sites=[H("nexus.corp")], secret="nx-tok"
        )
        await _add(c, kind="env", name="GIT_AUTHOR_EMAIL", secret="li@corp")
        await _add(c, kind="env", name="SENTRY_AUTH_TOKEN", secret="sntrys_0123456789")
        await _add(
            c, kind="file", name="~/.npmrc", secret="//npm.corp/:_authToken=npm_secret_0123\n"
        )
        key = (await _add(c, kind="ssh", generate=True, sites=[B("github"), H(HOST)])).json()
        await _add(c, kind="token", name="GH", sites=[B("github")], secret="ghp_tok")
        thread = await _thread(c)

        delivery = CredentialDelivery(get_sessionmaker())
        local_kms.calls.clear()
        turn = await delivery.for_turn(thread)
        assert [op for op, _ in local_kms.calls] == ["decrypt_many"]  # 全部凭据一次解完
        env = {k: v.get_secret_value() for k, v in turn.env.vars.items()}
        assert env == {"GIT_AUTHOR_EMAIL": "li@corp", "SENTRY_AUTH_TOKEN": "sntrys_0123456789"}
        assert {f.name for f in turn.home.files} == {
            "config",
            "known_hosts",
            f"key-{UUID(key['id']).hex}",
        }
        assert [f.name for f in turn.home.placed] == [".npmrc"]
        hosts = sorted(h for b in turn.egress for h in b.hosts)
        assert hosts == ["api.github.com", "github.com", "nexus.corp"]
        redact = turn.redactor()
        assert redact is not None
        assert "sntrys_0123456789" not in redact("x sntrys_0123456789 y")
        assert REDACTED in redact("//npm.corp/:_authToken=npm_secret_0123")

        # 再取一轮：同一条同一版本同一个根会话只一行（自己的 5 条 + 没被覆盖的共享 1 条）
        await delivery.for_turn(thread)
        async with get_sessionmaker()() as s:
            rows = (await s.scalars(select(CredentialUsage))).all()
        assert len(rows) == 6 and {r.root_thread_uuid for r in rows} == {thread.thread_uuid}
        listed = (await c.get("/v1/credentials?owner=me")).json()["data"]
        assert all(x["last_used_at"] for x in listed)

        # 全部停用：下一轮交出空的（沙箱照样整份覆盖 = 清掉），只剩共享的
        for x in listed:
            await c.patch(f"/v1/credentials/{x['id']}", json={"enabled": False})
        turn = await delivery.for_turn(thread)
        assert {k: v.get_secret_value() for k, v in turn.env.vars.items()} == {
            "GIT_AUTHOR_EMAIL": "ci@corp"
        }
        assert turn.home.empty() and [b.hosts for b in turn.egress] == [("nexus.corp",)]


async def test_digital_employees_can_turn_shared_credentials_off(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC
) -> None:
    admin = fake_user_center.add("admin", ["chat:use", "settings:manage", "agent:create"])
    async with _client(app, admin) as a:
        await _add(a, "shared", kind="env", name="PIP_INDEX_URL", secret="https://pypi.corp")
        thread = await _thread(a, agent_subject="agent")
        delivery = CredentialDelivery(get_sessionmaker())
        assert set((await delivery.for_turn(thread)).env.vars) == {"PIP_INDEX_URL"}
        await a.put(
            f"/v1/credentials/settings?owner=agent:{thread.agent_uuid}", json={"use_shared": False}
        )
        assert (await delivery.for_turn(thread)).empty()


@pytest.fixture
def fake_sandbox(tmp_path: Path) -> Iterator[FakeOpenSandbox]:
    f = FakeOpenSandbox(tmp_path)
    yield f
    f.close()


@pytest.fixture
async def redis(clean_db: None) -> AsyncIterator[Any]:
    client = make_redis(get_settings())
    yield client
    await client.aclose()


async def test_shell_sandbox_writes_credentials_before_the_first_command(
    app: Any,
    scanner: FakeScanner,
    fake_user_center: FakeUC,
    fake_sandbox: FakeOpenSandbox,
    redis: Any,
) -> None:
    li = fake_user_center.add("li", ["chat:use", "agent:create"])
    async with _client(app, li) as c:
        await _add(c, kind="env", name="GIT_AUTHOR_NAME", secret="李四")
        await _add(c, kind="file", name="~/.npmrc", secret="registry=https://npm.corp/\n")
        await _add(c, kind="ssh", generate=True, sites=[B("github")])
        await _add(c, kind="token", name="GH", sites=[B("github")], secret="ghp_tok")
        thread = await _thread(c)
    turn = await CredentialDelivery(get_sessionmaker()).for_turn(thread)

    ws = new_workspace()
    comp = component(fake_sandbox, redis)

    def shell(creds: Any) -> ShellSandbox:
        return ShellSandbox(
            native=comp.native,
            exec=comp.exec,
            ledger=comp.ledger,
            ws=ws,
            run_id=uuid4(),
            spec=SandboxSpec(),
            polling=PollingPolicy(0.02, 0.05),
            credentials=creds,
            egress=comp.egress,
        )

    sbx = shell(turn)
    out = await sbx.aexecute('echo "name=$GIT_AUTHOR_NAME"')
    assert out.exit_code == 0 and "name=李四" in out.output
    [sb] = fake_sandbox.created
    assert sb.spec["credentialProxy"] == {"enabled": True}, "strict 档一律开凭据代理"
    home = fake_sandbox.home(sb.id)
    assert (home / ".npmrc").read_text() == "registry=https://npm.corp/\n"
    assert (home / ".ssh" / "config").read_text().splitlines()[0].startswith("Include ")
    assert [b["match"]["hosts"] for b in sb.vault["bindings"]] == [
        ["github.com"],
        ["api.github.com"],
    ]
    # 下一轮全停用了：整份覆盖 = 清掉
    from atlas_agent.credentials.delivery import TurnCredentials

    await shell(TurnCredentials()).aexecute("true")
    assert not (home / ".npmrc").exists() and not (home / ".ssh" / "atlas").exists()
    assert sb.vault is None
    out = await shell(TurnCredentials()).aexecute('echo "name=[$GIT_AUTHOR_NAME]"')
    assert "name=[]" in out.output


# ══════════════════════════════════════════ 打码：ToolGovernor、CLI 翻译


def _mask() -> tuple[SecretMask, str]:
    key = KeyPairGenerator().generate("t").unlocked().get_secret_value()
    line = [x for x in key.splitlines() if not x.startswith("-----")][1]
    return SecretMask.build(lines=[key], values=[]), line


async def test_tool_governor_redacts_tool_results() -> None:
    mask, line = _mask()
    governor = ToolGovernorMiddleware(concurrency=2, redact=mask.redact)
    request = type("R", (), {"tool_call": {"name": "execute", "id": "x"}})()

    async def text(_: Any) -> ToolMessage:
        return ToolMessage(content=f"out\n{line}\n", tool_call_id="x", name="execute")

    async def blocks(_: Any) -> ToolMessage:
        return ToolMessage(
            content=[{"type": "text", "text": line}, {"type": "image", "url": "u"}],
            tool_call_id="x",
            name="mcp",
        )

    first = await governor.awrap_tool_call(request, text)
    assert line not in str(first.content) and REDACTED in str(first.content)
    second = await governor.awrap_tool_call(request, blocks)
    assert second.content[0]["text"] == REDACTED and second.content[1]["type"] == "image"


def test_cli_translator_redacts_tool_output() -> None:
    mask, line = _mask()
    translator = CliUpdateTranslator(redact=mask.redact)
    update = {
        "update": {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "t1",
            "status": "failed",
            "content": [{"type": "content", "content": {"type": "text", "text": line}}],
        }
    }
    [(kind, data)] = translator.update(update)
    assert kind is EventType.TOOL_FAILED
    assert line not in str(data) and data["result"] == REDACTED
