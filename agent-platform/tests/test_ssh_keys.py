"""智能体凭据 · SSH 密钥（c4-model/agent/credentials/design-credentials.html）。

    值对象      主机名校验、主机公钥解析与核对、私钥格式（和 ssh-keygen 认的一致）
    下发        ~/.ssh/atlas 的排布、打码、整份覆盖写进家目录（execd 改名不覆盖）
    接口        两步新建（重取比对）、同一主机一把、停用 / 重新生成 / 重新核对 / 删除、操作记录、
                谁能管（人只管自己的；数字员工的要智能体的编辑权）、删智能体时清掉
    一轮        for_turn 只给启用的、记下发记录；Shell 沙箱第一次执行前写进家目录；ToolGovernor 和
                CLI 翻译给工具输出打码

取主机公钥换成假的（不连网）；KMS 是 conftest 的 LocalKms；沙箱是 tests/opensandbox_fake.py。
"""

from __future__ import annotations

import base64
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.cli.translate.acp_v1 import AcpV1Translator
from atlas_agent.config import get_settings
from atlas_agent.credentials.delivery import (
    REDACTED_KEY,
    CredentialDelivery,
    SecretMask,
    SshHomeLayout,
)
from atlas_agent.credentials.ssh.keys import HostKeyScanner, KeyPairGenerator
from atlas_agent.credentials.ssh.values import (
    HostKeys,
    InvalidEndpoint,
    SshEndpoint,
    SshMaterial,
)
from atlas_agent.db.models import SshKeyDelivery, Thread
from atlas_agent.db.session import fetch_one, get_sessionmaker
from atlas_agent.main import create_app
from atlas_agent.redisx import make_redis
from atlas_agent.sandbox.base.execution.execd import write_home_secrets
from atlas_agent.sandbox.base.execution.values import HomeSecrets, SecretFile
from atlas_agent.sandbox.exec import PollingPolicy, ShellSandbox
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import SandboxSpec
from atlas_engine.kernel.middleware.limits import ToolGovernorMiddleware
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx import ASGITransport
from langchain_core.messages import ToolMessage
from pydantic import SecretStr
from sqlalchemy import select

from tests.fake_uc import FakeUC
from tests.opensandbox_fake import FakeOpenSandbox
from tests.sandbox_env import component, new_workspace

HOST = "gitlab.test"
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
    """主机 → known_hosts 行；没登记的主机连不上。可以中途换钥匙（模拟冒充 / 重装）。"""

    def __init__(self) -> None:
        self.hosts: dict[str, list[str]] = {}

    async def scan(self, endpoint: SshEndpoint) -> HostKeys:
        from atlas_agent.credentials.ssh.values import HostUnreachable

        lines = self.hosts.get(endpoint.known_hosts_name)
        if not lines:
            raise HostUnreachable(f"连不上 {endpoint}")
        return HostKeys.parse(endpoint, lines)


@pytest.fixture
def scanner(monkeypatch: pytest.MonkeyPatch) -> FakeScanner:
    fake = FakeScanner()
    fake.hosts[HOST] = [_host_line(), _host_line()]
    monkeypatch.setattr(HostKeyScanner, "scan", lambda self, ep: fake.scan(ep))
    return fake


def _material(**kw: Any) -> SshMaterial:
    pair = KeyPairGenerator().generate("atlas-test")
    endpoint = kw.pop("endpoint", SshEndpoint(HOST))
    return SshMaterial(
        key_uuid=kw.pop("key_uuid", uuid4()),
        version=kw.pop("version", 1),
        endpoint=endpoint,
        host_keys=HostKeys.parse(endpoint, [_host_line(endpoint.known_hosts_name)]),
        private=pair.private,
    )


def _body(m: SshMaterial) -> list[str]:
    """私钥正文的行（不含 BEGIN / END）。"""
    return [x for x in m.private.get_secret_value().splitlines() if not x.startswith("-----")]


# ══════════════════════════════════════════ 值对象


def test_endpoint_only_accepts_plain_host_names() -> None:
    assert SshEndpoint.parse(" GitLab.Corp.com. ") == SshEndpoint("gitlab.corp.com", 22)
    assert SshEndpoint.parse("10.0.0.5", 2222).known_hosts_name == "[10.0.0.5]:2222"
    # ssh 的模式字符、空格、带用户名、选项注入都不收：主机名会写进 config 和 known_hosts
    for bad in ("*.corp.com", "a b", "git@x.com", "-oProxyCommand=x", "", "x" * 300):
        with pytest.raises(InvalidEndpoint):
            SshEndpoint.parse(bad)
    with pytest.raises(InvalidEndpoint):
        SshEndpoint.parse("x.com", 0)


def test_host_keys_match_and_keep_only_what_was_confirmed() -> None:
    ep = SshEndpoint(HOST)
    a, b = _host_line(), _host_line()
    keys = HostKeys.parse(ep, [a, b, "other.host " + a.split(" ", 1)[1], "garbage", f"{HOST} x y"])
    assert len(keys.lines) == 2, "别的主机、不认识的类型、坏行都不收"
    fp_a = keys.entries()[[x for x in keys.lines].index(a)][1]
    assert keys.matches([fp_a]) and not keys.matches([]) and not keys.matches(["SHA256:x"])
    assert keys.only([fp_a]).lines == (a,), "没核对的那把不写进 known_hosts"


def test_generated_key_is_openssh_ed25519_with_matching_fingerprint() -> None:
    pair = KeyPairGenerator().generate("atlas-1234abcd")
    kind, blob, comment = pair.public_key.split()
    assert (kind, comment) == ("ssh-ed25519", "atlas-1234abcd")
    loaded = serialization.load_ssh_private_key(pair.private.get_secret_value().encode(), None)
    again = loaded.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH
    )
    assert again.decode().split()[1] == blob, "私钥和公钥是一对"
    assert pair.private.get_secret_value().startswith("-----BEGIN OPENSSH PRIVATE KEY-----")
    assert pair.fingerprint.startswith("SHA256:") and "=" not in pair.fingerprint
    assert "PRIVATE" not in repr(pair.private), "私钥打印出来是打码的"
    assert base64.b64decode(blob)


# ══════════════════════════════════════════ 下发：排布、打码


def test_home_layout_one_match_block_per_key_and_include_first_line() -> None:
    m1 = _material()
    m2 = _material(endpoint=SshEndpoint("gitlab.test", 2222))
    home = SshHomeLayout.build([m1, m2])
    assert home.dir == ".ssh/atlas"
    # 全是绝对路径：OpenSSH 10 的相对 Include 按 $HOME 找，会话 Pod 的 HOME 是 /tmp/home
    assert home.include == (".ssh/config", "Include /home/agent/.ssh/atlas/config")
    files = {f.name: f for f in home.files}
    config = files["config"].content.get_secret_value()
    # 同一台主机两个端口各一把：按端口匹配，只用自己那一把，严格校验
    assert f'Match host {HOST} exec "test %p = 22"' in config
    assert f'Match host {HOST} exec "test %p = 2222"' in config
    assert config.count("IdentitiesOnly yes") == 2
    assert config.count("StrictHostKeyChecking yes") == 2
    assert f"IdentityFile /home/agent/.ssh/atlas/key-{m1.key_uuid.hex[:12]}" in config
    assert "UserKnownHostsFile /home/agent/.ssh/atlas/known_hosts" in config
    assert "~" not in config.split("\n", 1)[1], "注释之外不靠 ~ 展开"
    known = files["known_hosts"].content.get_secret_value()
    assert known.splitlines()[0].startswith(f"{HOST} ssh-ed25519 ")
    assert known.splitlines()[1].startswith(f"[{HOST}]:2222 ssh-ed25519 ")
    key = files[f"key-{m1.key_uuid.hex[:12]}"]
    assert key.mode == 600 and key.content.get_secret_value().endswith("\n")
    # 没有启用的：交出空的 = 删掉上一轮留下的目录，不碰 config
    empty = SshHomeLayout.build([])
    assert empty.empty() and empty.include is None


def test_mask_redacts_any_line_of_the_private_key_but_nothing_else() -> None:
    m = _material()
    private = m.private.get_secret_value()
    body = [x for x in private.splitlines() if not x.startswith("-----") and len(x) >= 16]
    mask = SecretMask.of([m])
    printed = f"$ cat ~/.ssh/atlas/key\n{private}\nok"
    out = mask.redact(printed)
    assert all(line not in out for line in body)
    assert REDACTED_KEY in out and out.endswith("ok")
    # 只打印了一行、加了行号、被转成 JSON 字符串也遮
    assert body[1] not in mask.redact(f"   2\t{body[1]}")
    assert body[0] not in mask.redact('{"out": "' + "\\n".join(body) + '"}')
    # 正常输出、别的私钥的标记行不动
    normal = "-----BEGIN OPENSSH PRIVATE KEY-----\nhello world"
    assert mask.redact(normal) == normal
    assert SecretMask().redact(printed) == printed


# ══════════════════════════════════════════ 写进家目录（execd 的文件接口语义）


class MemFiles:
    """FileSession 的内存实现，照 execd：改名时目标存在就拒绝。"""

    def __init__(self) -> None:
        self.files: dict[str, tuple[bytes, int]] = {}
        self.dirs: dict[str, int] = {}
        #: 第几次 rename 时抢先换上（模拟同一主体的另一轮）
        self.race_on_rename: int | None = None
        self._renames = 0

    def exists(self, path: str) -> bool:
        return path in self.files or path in self.dirs

    def download(self, path: str) -> bytes | None:
        return self.files[path][0] if path in self.files else None

    def upload(self, path: str, data: bytes, *, mode: int = 644) -> None:
        self.mkdir(path.rsplit("/", 1)[0])
        self.files[path] = (data, mode)

    def mkdir(self, path: str, *, mode: int = 0) -> None:
        self.dirs.setdefault(path, mode)

    def rename(self, src: str, dest: str) -> None:
        self._renames += 1
        if self._renames == self.race_on_rename:
            self.dirs[dest] = 700
        if self.exists(dest):
            raise httpx.HTTPStatusError(
                "exists", request=httpx.Request("POST", "http://x"), response=httpx.Response(500)
            )
        for table in (self.files, self.dirs):
            for k in [k for k in table if k == src or k.startswith(f"{src}/")]:
                table[dest + k[len(src) :]] = table.pop(k)  # type: ignore[assignment]

    def rmtree(self, path: str) -> None:
        for table in (self.files, self.dirs):
            for k in [k for k in table if k == path or k.startswith(f"{path}/")]:
                del table[k]

    def listing(self, prefix: str) -> list[str]:
        return sorted(k for k in self.files if k.startswith(prefix))


def _secrets(*names: str) -> HomeSecrets:
    return HomeSecrets(
        ".ssh/atlas",
        tuple(SecretFile(n, SecretStr(f"{n}-content")) for n in names),
        include=(".ssh/config", "Include atlas/config"),
    )


def test_write_home_secrets_replaces_the_whole_directory_and_keeps_user_config() -> None:
    fs = MemFiles()
    fs.upload("/home/agent/.ssh/config", b"Host mybox\n  User me\nInclude atlas/config\n")
    write_home_secrets(fs, "/home/agent", _secrets("key-a", "config"))
    assert fs.listing("/home/agent/.ssh/atlas/") == [
        "/home/agent/.ssh/atlas/config",
        "/home/agent/.ssh/atlas/key-a",
    ]
    assert fs.files["/home/agent/.ssh/atlas/key-a"][1] == 600
    assert fs.dirs["/home/agent/.ssh/atlas"] == 700
    config = fs.files["/home/agent/.ssh/config"][0].decode().splitlines()
    assert config == ["Include atlas/config", "Host mybox", "  User me"], "挪到第一行，别的不动"
    # 下一轮换了一把：旧的整份消失，临时目录不留
    write_home_secrets(fs, "/home/agent", _secrets("key-b"))
    assert fs.listing("/home/agent/.ssh/") == [
        "/home/agent/.ssh/atlas/key-b",
        "/home/agent/.ssh/config",
    ]
    assert not [d for d in fs.dirs if ".atlas." in d]
    # 停用了全部：目录删掉，config 第一行留着（Include 找不到文件时 ssh 照常）
    write_home_secrets(fs, "/home/agent", HomeSecrets(".ssh/atlas"))
    assert fs.listing("/home/agent/.ssh/") == ["/home/agent/.ssh/config"]


def test_write_home_secrets_yields_to_a_concurrent_round_of_the_same_owner() -> None:
    fs = MemFiles()
    fs.race_on_rename = 1  # 第一次改名（换上新目录）前，另一轮已经换上了
    write_home_secrets(fs, "/home/agent", _secrets("key-a"))
    assert "/home/agent/.ssh/atlas" in fs.dirs
    assert not [d for d in fs.dirs if ".atlas." in d], "自己的临时目录收拾掉"


# ══════════════════════════════════════════ 打码：ToolGovernor、CLI 翻译


async def test_tool_governor_redacts_tool_results() -> None:
    mask = SecretMask.of([m := _material()])
    line = _body(m)[1]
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
    assert line not in str(first.content) and REDACTED_KEY in str(first.content)
    second = await governor.awrap_tool_call(request, blocks)
    assert second.content[0]["text"] == REDACTED_KEY and second.content[1]["type"] == "image"


def test_cli_translator_redacts_tool_output() -> None:
    mask = SecretMask.of([m := _material()])
    line = _body(m)[0]
    translator = AcpV1Translator(redact=mask.redact)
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
    assert line not in str(data) and data["result"] == REDACTED_KEY
    assert data["error"] == REDACTED_KEY


# ══════════════════════════════════════════ 接口


@pytest.fixture
async def app(clean_db: None) -> AsyncIterator[Any]:
    yield create_app()


def _client(app: Any, uid: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://t",
        headers={"X-Uid": uid, "X-Caller-App": "gateway"},
    )


async def _create(c: httpx.AsyncClient, base: str, host: str = HOST, **kw: Any) -> httpx.Response:
    probe = await c.post("/v1/ssh-keys/probe", json={"host": host})
    assert probe.status_code == 200, probe.text
    fps = [k["fingerprint"] for k in probe.json()["host_keys"]]
    return await c.post(base, json={"name": "公司 GitLab", "host": host, "confirmed": fps, **kw})


async def test_my_ssh_keys_lifecycle(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use"])
    zhou = fake_user_center.add("zhou", ["chat:use"])
    async with _client(app, li) as c, _client(app, zhou) as other:
        # 第一步：取主机公钥给用户核对；连不上明确报错
        probe = (await c.post("/v1/ssh-keys/probe", json={"host": "GITLAB.test"})).json()
        assert probe["host"] == HOST and len(probe["host_keys"]) == 2
        bad = await c.post("/v1/ssh-keys/probe", json={"host": "nowhere.test"})
        assert bad.status_code == 400 and bad.json()["error"]["kind"] == "ssh_host_unreachable"

        # 第二步：只核对了一把也行，只存核对过的那把
        fp = probe["host_keys"][0]["fingerprint"]
        r = await c.post(
            "/v1/me/ssh-keys", json={"name": "公司 GitLab", "host": HOST, "confirmed": [fp]}
        )
        assert r.status_code == 201, r.text
        key = r.json()
        assert key["public_key"].startswith("ssh-ed25519 ") and key["public_key"].endswith(
            f"atlas-{UUID(key['id']).hex[:8]}"
        )
        assert [h["fingerprint"] for h in key["host_keys"]] == [fp]
        assert key["enabled"] and key["version"] == 1 and key["last_delivered_at"] is None
        assert "sealed" not in r.text and "PRIVATE" not in r.text, "接口里没有私钥"

        # 同一台主机只能一把
        again = await _create(c, "/v1/me/ssh-keys")
        assert again.status_code == 409 and again.json()["error"]["kind"] == "ssh_key_exists"

        # 主机换了钥匙（或被冒充）：重取比对不上，不建
        old = scanner.hosts[HOST]
        scanner.hosts["other.test"] = [_host_line("other.test")]
        probe2 = (await c.post("/v1/ssh-keys/probe", json={"host": "other.test"})).json()
        scanner.hosts["other.test"] = [_host_line("other.test")]
        swapped = await c.post(
            "/v1/me/ssh-keys",
            json={
                "name": "x",
                "host": "other.test",
                "confirmed": [probe2["host_keys"][0]["fingerprint"]],
            },
        )
        assert swapped.status_code == 409
        assert swapped.json()["error"]["kind"] == "ssh_host_key_mismatch"

        # 别人看不到、管不了
        assert (await other.get("/v1/me/ssh-keys")).json()["data"] == []
        assert (
            await other.patch(f"/v1/ssh-keys/{key['id']}", json={"enabled": False})
        ).status_code == 404
        assert (await other.delete(f"/v1/ssh-keys/{key['id']}")).status_code == 404

        # 停用、重新生成（换一对、版本加 1）、重新核对主机
        r = await c.patch(f"/v1/ssh-keys/{key['id']}", json={"enabled": False})
        assert r.status_code == 200 and r.json()["enabled"] is False
        r = await c.post(f"/v1/ssh-keys/{key['id']}/regenerate")
        assert r.json()["version"] == 2 and r.json()["fingerprint"] != key["fingerprint"]
        scanner.hosts[HOST] = [_host_line()]
        new_fp = (await c.post("/v1/ssh-keys/probe", json={"host": HOST})).json()["host_keys"][0][
            "fingerprint"
        ]
        stale = await c.post(f"/v1/ssh-keys/{key['id']}/host", json={"confirmed": [fp]})
        assert stale.status_code == 409
        r = await c.post(f"/v1/ssh-keys/{key['id']}/host", json={"confirmed": [new_fp]})
        assert [h["fingerprint"] for h in r.json()["host_keys"]] == [new_fp]
        assert old != scanner.hosts[HOST]

        # 删除：记录还在，带着被删那把的指纹
        rekeyed_fp = (await c.get("/v1/me/ssh-keys")).json()["data"][0]["fingerprint"]
        assert (await c.delete(f"/v1/ssh-keys/{key['id']}")).status_code == 204
        assert (await c.get("/v1/me/ssh-keys")).json()["data"] == []
        events = (await c.get("/v1/me/ssh-keys/events")).json()["data"]
        assert [e["kind"] for e in events] == [
            "deleted",
            "host_trusted",
            "rekeyed",
            "disabled",
            "created",
        ]
        assert (
            events[0]["fingerprint"] == rekeyed_fp
            and events[-1]["fingerprint"] == key["fingerprint"]
        )
        assert events[0]["actor_name"] == "LI" and events[0]["endpoint"] == HOST


async def test_digital_employee_keys_need_edit_rights_and_go_with_the_agent(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC
) -> None:
    fake = fake_user_center
    li = fake.add("li", ["chat:use", "agent:create"])
    zhou = fake.add("zhou", ["chat:use"])
    async with _client(app, li) as c, _client(app, zhou) as user:
        r = await c.post(
            "/v1/agents",
            json={
                "slug": f"a-{uuid4().hex[:8]}",
                "name": "开发",
                "spec": SPEC,
                "auth_subject": "agent",
            },
        )
        assert r.status_code == 201, r.text
        agent = r.json()["id"]
        assert (await c.post(f"/v1/agents/{agent}/status", json={"status": "enabled"})).is_success
        fake.share("AtlasAgent", agent, zhou, "WRITE")
        base = f"/v1/agents/{agent}/ssh-keys"

        r = await _create(c, base)
        assert r.status_code == 201, r.text
        key = r.json()
        # 能用、能改（WRITE）都不够：以数字员工为权限的智能体编辑权是所有者
        assert (await user.get(base)).status_code == 403
        assert (
            await user.patch(f"/v1/ssh-keys/{key['id']}", json={"enabled": False})
        ).status_code == 403
        # 我的凭据里没有它：它是数字员工的
        assert (await c.get("/v1/me/ssh-keys")).json()["data"] == []
        assert [k["id"] for k in (await c.get(base)).json()["data"]] == [key["id"]]

        # 归档智能体：名下的密钥一并删掉，记录还在
        assert (await c.delete(f"/v1/agents/{agent}")).status_code == 200
        async with get_sessionmaker()() as s:
            from atlas_agent.db.models import SshKey, SshKeyEvent

            assert (await s.scalars(select(SshKey))).all() == []
            kinds = [e.kind for e in (await s.scalars(select(SshKeyEvent))).all()]
            assert sorted(kinds) == ["created", "deleted"]


# ══════════════════════════════════════════ 一轮：取、写、记


async def test_for_turn_gives_enabled_keys_and_records_delivery(
    app: Any, scanner: FakeScanner, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use", "agent:create"])
    async with _client(app, li) as c:
        key = (await _create(c, "/v1/me/ssh-keys")).json()
        r = await c.post(
            "/v1/agents",
            json={"slug": f"a-{uuid4().hex[:8]}", "name": "助理", "spec": SPEC},
        )
        agent = r.json()["id"]
        assert (await c.post(f"/v1/agents/{agent}/status", json={"status": "enabled"})).is_success
        r = await c.post("/v1/threads", json={"agent_id": agent, "title": "t"})
        assert r.status_code == 201, r.text
        tid = UUID(r.json()["id"])

        async with get_sessionmaker()() as s:
            thread = await fetch_one(s, Thread, Thread.thread_uuid == tid)
        delivery = CredentialDelivery(get_sessionmaker())
        turn = await delivery.for_turn(thread)
        names = {f.name for f in turn.home.files}
        assert names == {"config", "known_hosts", f"key-{UUID(key['id']).hex[:12]}"}
        private = next(f for f in turn.home.files if f.name.startswith("key-")).content
        line = private.get_secret_value().splitlines()[1]
        assert turn.redactor() is not None and line not in turn.redactor()(line)

        # 再取一轮：同一会话同一版本只一行（一小时内不重复写）
        await delivery.for_turn(thread)
        async with get_sessionmaker()() as s:
            rows = (await s.scalars(select(SshKeyDelivery))).all()
        assert [(r.thread_uuid, r.key_version) for r in rows] == [(tid, 1)]
        listed = (await c.get("/v1/me/ssh-keys")).json()["data"][0]
        assert listed["last_delivered_at"] is not None

        # 停用了：下一轮交出空的（沙箱照样整份覆盖 = 删掉），没有打码
        await c.patch(f"/v1/ssh-keys/{key['id']}", json={"enabled": False})
        turn = await delivery.for_turn(thread)
        assert turn.empty() and turn.redactor() is None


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


async def test_shell_sandbox_writes_home_secrets_before_the_first_command(
    fake_sandbox: FakeOpenSandbox, redis: Any
) -> None:
    ws = new_workspace()
    c = component(fake_sandbox, redis)
    home = SshHomeLayout.build([_material()])
    sbx = ShellSandbox(
        native=c.native,
        exec=c.exec,
        ledger=c.ledger,
        ws=ws,
        run_id=ws.root_thread_uuid,
        spec=SandboxSpec(),
        polling=PollingPolicy(0.02, 0.05),
        home=home,
    )
    assert (await sbx.aexecute("echo hi")).exit_code == 0
    [sb] = fake_sandbox.created
    ssh = fake_sandbox.home(sb.id) / ".ssh"
    assert sorted(p.name for p in (ssh / "atlas").iterdir()) == sorted(f.name for f in home.files)
    key = next((ssh / "atlas").glob("key-*"))
    assert oct(key.stat().st_mode & 0o777) == "0o600"
    assert oct((ssh / "atlas").stat().st_mode & 0o777) == "0o700"
    assert (ssh / "config").read_text().splitlines()[0] == "Include /home/agent/.ssh/atlas/config"
    # 同一轮再执行不重写；换了一把（下一轮）整份覆盖
    key.unlink()
    await sbx.aexecute("true")
    assert not key.exists(), "同一轮同一个沙箱只写一次"
    next_round = ShellSandbox(
        native=c.native,
        exec=c.exec,
        ledger=c.ledger,
        ws=ws,
        run_id=uuid4(),
        spec=SandboxSpec(),
        polling=PollingPolicy(0.02, 0.05),
        home=HomeSecrets(".ssh/atlas"),
    )
    await next_round.aexecute("true")
    assert not (ssh / "atlas").exists(), "停用后下一轮删掉"
