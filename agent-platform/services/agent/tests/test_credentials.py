"""凭据组件的纯计算部分和沙箱基座（c4-model/agent/credentials/design-credentials.html）。

    类型        认私钥（OpenSSH、PEM、带口令、误贴公钥）、五种规则的校验和占槽
    生效        同一个槽自己的覆盖共享的；占几个槽的只被覆盖一部分时照样保留
    下发        ~/.ssh/atlas 的排布（身份变了的主机跳过）、令牌按网站的规矩带、命令环境、打码
    基座        HOME 整份覆盖、散放文件按清单增删（清单在沙箱里，不信 ..）、命令环境文件的写法；
                Credential Vault 整份覆盖、多请求头、没开凭据代理的不重试

接口、库、一轮的下发见 test_credential_store.py。
"""

from __future__ import annotations

import base64
import os
import struct
import textwrap
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import bcrypt
import httpx
import pytest
from atlas_agent.credentials.delivery.layouts import (
    EgressBindings,
    EnvLayout,
    Opened,
    SshHomeLayout,
)
from atlas_agent.credentials.delivery.mask import REDACTED, SecretMask
from atlas_agent.credentials.delivery.notice import CredentialNotice
from atlas_agent.credentials.effective import OverridePolicy
from atlas_agent.credentials.kinds import (
    CredentialKind,
    CredentialKinds,
    Current,
    Draft,
    InvalidCredential,
    KeyPairGenerator,
    OpenSshPrivateKey,
    PassphraseRequired,
    PrivateKeyRejected,
    normalize_path,
)
from atlas_agent.credentials.sites.builtin import BuiltinSites
from atlas_agent.credentials.sites.values import HostKeys, Site, SshEndpoint
from atlas_agent.credentials.store.values import OpenCredential
from atlas_agent.sandbox.base.execution.execd import (
    UnwritableEnvValue,
    env_file_body,
    write_home_secrets,
)
from atlas_agent.sandbox.base.execution.values import HomeSecrets, SandboxEnv, SecretFile
from atlas_agent.sandbox.base.lifecycle.server import Endpoint
from atlas_agent.sandbox.base.network.egress import (
    CredentialProxyOff,
    EgressError,
    OpenSandboxEgress,
)
from atlas_agent.sandbox.base.network.policy import NetworkPolicy
from atlas_agent.sandbox.base.network.vault import CredentialBinding, vault_body
from atlas_base import uuid7
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from pydantic import SecretStr

from tests.opensandbox_fake import FakeOpenSandbox, FakeSandbox

KINDS = CredentialKinds()
GITHUB = BuiltinSites.get("github")
assert GITHUB is not None
GITLAB = BuiltinSites.get("gitlab")
assert GITLAB is not None


def _custom(text: str) -> Site:
    return Site.custom(SshEndpoint.of_text(text))


# ══════════════════════════════════════════ 类型：认私钥


def _openssh(key: Any, password: bytes | None = None) -> str:
    enc = (
        serialization.BestAvailableEncryption(password)
        if password
        else serialization.NoEncryption()
    )
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, enc
    ).decode()


def test_openssh_keys_are_recognized_and_normalized() -> None:
    key = ed25519.Ed25519PrivateKey.generate()
    parsed = OpenSshPrivateKey.parse("\n  " + _openssh(key) + "\n\n")
    pub = key.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH
    )
    assert parsed.key_type == "ED25519"
    assert parsed.public_key.startswith(pub.decode())
    raw = base64.b64decode(pub.split()[1])
    import hashlib

    fp = base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
    assert parsed.fingerprint == f"SHA256:{fp}"
    assert parsed.unlocked().get_secret_value().startswith("-----BEGIN OPENSSH PRIVATE KEY-----")
    assert parsed.unlocked().get_secret_value().endswith("\n")
    # RSA（传统 PEM）、ECDSA（PKCS8）也认，统一转成 OpenSSH 格式
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = rsa_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()
    assert OpenSshPrivateKey.parse(pem).key_type == "RSA 2048"
    ec_key = ec.generate_private_key(ec.SECP256R1())
    pkcs8 = ec_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    parsed_ec = OpenSshPrivateKey.parse(pkcs8)
    assert parsed_ec.key_type == "ECDSA P-256"
    assert "OPENSSH PRIVATE KEY" in parsed_ec.unlocked().get_secret_value()


def test_passphrase_protected_keys_need_the_passphrase_once() -> None:
    text = _openssh(ed25519.Ed25519PrivateKey.generate(), b"s3cret")
    with pytest.raises(PassphraseRequired):
        OpenSshPrivateKey.parse(text)
    with pytest.raises(PrivateKeyRejected, match="密码不对"):
        OpenSshPrivateKey.parse(text, SecretStr("wrong"))
    parsed = OpenSshPrivateKey.parse(text, SecretStr("s3cret"))
    # 只保管解开的原文：智能体用的时候没人能输口令
    assert "aes256" not in base64.b64decode(
        "".join(parsed.unlocked().get_secret_value().splitlines()[1:-1])
    ).decode(errors="replace")


def _sealed_with_comment(password: bytes, comment: bytes) -> str:
    """和 ssh-keygen -N 口令 -C 备注 生成的一个格式（bcrypt、aes256-ctr）。每次现生成一把。

    cryptography 写出来的私钥备注总是空的，所以在它写的明文格式上填好备注再加密。
    """

    def field(data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + data

    key = ed25519.Ed25519PrivateKey.generate()
    head, *_, tail = _openssh(key).splitlines()
    raw = serialization.Encoding.Raw
    public = key.public_key().public_bytes(raw, serialization.PublicFormat.Raw)
    seed = key.private_bytes(raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    kind = field(b"ssh-ed25519")
    section = b"\1\2\3\4" * 2 + kind + field(public) + field(seed + public) + field(comment)
    section += bytes(range(1, 1 + -len(section) % 16))
    salt, rounds = os.urandom(16), 16
    material = bcrypt.kdf(password, salt, 48, rounds, ignore_few_rounds=True)
    sealer = Cipher(algorithms.AES(material[:32]), modes.CTR(material[32:])).encryptor()
    blob = b"openssh-key-v1\0" + field(b"aes256-ctr") + field(b"bcrypt")
    blob += field(field(salt) + struct.pack(">I", rounds)) + struct.pack(">I", 1)
    blob += field(kind + field(public)) + field(sealer.update(section) + sealer.finalize())
    return "\n".join([head, *textwrap.wrap(base64.b64encode(blob).decode(), 70), tail, ""])


def test_comment_is_read_even_from_a_passphrase_protected_key() -> None:
    """ssh-keygen 生成的带口令的私钥：备注也是加密的，解开后读出来当名称。"""
    text = _sealed_with_comment(b"pw", b"zhou@work-pc")
    parsed = OpenSshPrivateKey.parse(text, SecretStr("pw"))
    assert parsed.comment == "zhou@work-pc"
    assert parsed.public_key.endswith(" zhou@work-pc")
    v = KINDS.validate(
        CredentialKind.SSH,
        Draft(sites=(GITHUB,), secret=SecretStr(text), passphrase=SecretStr("pw")),
    )
    assert v.name == "zhou@work-pc" and v.public["source"] == "import"


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0Sd zhou@mac", "这是公钥"),
        ("hello", "没认出私钥"),
        ("-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----", "不完整"),
        ("", "请粘贴私钥"),
    ],
)
def test_wrong_pastes_get_a_clear_reason(text: str, match: str) -> None:
    with pytest.raises(PrivateKeyRejected, match=match):
        OpenSshPrivateKey.parse(text)


def test_short_rsa_keys_are_refused() -> None:
    weak = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    pem = weak.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    with pytest.raises(PrivateKeyRejected, match="太短"):
        OpenSshPrivateKey.parse(pem)


# ══════════════════════════════════════════ 类型：五种规则


def test_ssh_rule_slots_one_per_ssh_endpoint() -> None:
    gen = KINDS.generate_ssh((GITHUB, _custom("git.corp.example:2222")), "Atlas · 周")
    assert [s.text for s in gen.slots or ()] == [
        "ssh:github.com:22",
        "ssh:git.corp.example:2222",
    ]
    assert gen.public["source"] == "generate" and gen.public["public_key"].endswith("Atlas · 周")
    # 修改只能改名称、网站；不能换私钥
    current = Current("x", gen.public, ("github",), True)
    renamed = KINDS.validate(CredentialKind.SSH, Draft(name="新名字"), current)
    assert renamed.slots is None and renamed.sites is None and renamed.name == "新名字"
    with pytest.raises(InvalidCredential, match="不能改私钥"):
        KINDS.validate(CredentialKind.SSH, Draft(secret=SecretStr("k")), current)


def test_token_rule_code_hosts_need_no_choice_other_sites_do() -> None:
    v = KINDS.validate(
        CredentialKind.TOKEN,
        Draft(name="GH", sites=(GITHUB,), secret=SecretStr("ghp_0123456789abcd")),
    )
    assert [s.text for s in v.slots or ()] == ["http:github.com", "http:api.github.com"]
    assert v.public["code_hosts"] == {"github.com": "github", "api.github.com": "github"}
    assert v.public["tail"] == "abcd" and v.public["how"] is None
    custom = _custom("nexus.corp.example")
    basic = KINDS.validate(
        CredentialKind.TOKEN,
        Draft(
            name="Nexus",
            sites=(custom,),
            secret=SecretStr("tok-0123456789"),
            how="basic",
            username="ci",
        ),
    )
    assert basic.public["how"] == "basic" and basic.public["username"] == "ci"
    with pytest.raises(InvalidCredential, match="用户名"):
        KINDS.validate(
            CredentialKind.TOKEN,
            Draft(name="x", sites=(custom,), secret=SecretStr("t"), how="basic"),
        )
    with pytest.raises(InvalidCredential, match="请求头名不合法"):
        KINDS.validate(
            CredentialKind.TOKEN,
            Draft(name="x", sites=(custom,), secret=SecretStr("t"), how="header", header="Host"),
        )
    with pytest.raises(InvalidCredential, match="一行"):
        KINDS.validate(
            CredentialKind.TOKEN, Draft(name="x", sites=(GITHUB,), secret=SecretStr("a\nb"))
        )


def test_password_rule_one_site_and_a_username() -> None:
    with pytest.raises(InvalidCredential, match="一个网站"):
        KINDS.validate(
            CredentialKind.PASSWORD,
            Draft(name="x", sites=(GITHUB, GITLAB), secret=SecretStr("p"), username="u"),
        )
    v = KINDS.validate(
        CredentialKind.PASSWORD,
        Draft(
            name="Nexus", sites=(_custom("nexus.x.example"),), secret=SecretStr("p"), username="u"
        ),
    )
    assert [s.text for s in v.slots or ()] == ["http:nexus.x.example"]
    assert v.public == {"username": "u"}


def test_env_rule_names_values_and_the_secret_switch() -> None:
    for bad in ("lower", "1ABC", "PATH", "ATLAS_X", "EXECD_ENVS"):
        with pytest.raises(InvalidCredential):
            KINDS.validate(CredentialKind.ENV, Draft(name=bad, secret=SecretStr("v")))
    plain = KINDS.validate(
        CredentialKind.ENV, Draft(name="GIT_AUTHOR_NAME", secret=SecretStr("周"))
    )
    assert plain.public == {"secret": False, "value": "周", "tail": None}
    assert plain.secret is None and plain.clear_secret
    # 名字像机密的默认勾上
    token = KINDS.validate(
        CredentialKind.ENV, Draft(name="SENTRY_AUTH_TOKEN", secret=SecretStr("abcdefgh12345678"))
    )
    assert token.public["secret"] is True and token.public["value"] is None
    assert token.secret is not None and token.public["tail"] == "5678"
    # 非机密改成机密：原来的值收进密文；改回非机密要重填
    current = Current("GIT_AUTHOR_NAME", plain.public, (), False)
    up = KINDS.validate(CredentialKind.ENV, Draft(secret_flag=True), current)
    assert up.secret is not None and up.secret.get_secret_value() == "周"
    with pytest.raises(InvalidCredential, match="重新填值"):
        KINDS.validate(
            CredentialKind.ENV, Draft(secret_flag=False), Current("X", {"secret": True}, (), True)
        )
    with pytest.raises(InvalidCredential, match="单引号和 \\$"):
        KINDS.validate(CredentialKind.ENV, Draft(name="X_Y", secret=SecretStr("it's $HOME")))


@pytest.mark.parametrize(
    ("raw", "ok"),
    [
        ("~/.npmrc", "~/.npmrc"),
        ("  ~/.kube/config ", "~/.kube/config"),
        ("/etc/passwd", None),
        ("~/../etc/passwd", None),
        ("~/a//b", None),
        ("~/.ssh/atlas/config", None),
        ("~/.atlas/credential-files", None),
        ("~/", None),
    ],
)
def test_file_paths_stay_under_home_and_out_of_platform_dirs(raw: str, ok: str | None) -> None:
    if ok is None:
        with pytest.raises(InvalidCredential):
            normalize_path(raw)
    else:
        assert normalize_path(raw) == ok


def test_file_rule_counts_lines_and_slots_by_path() -> None:
    v = KINDS.validate(
        CredentialKind.FILE,
        Draft(
            name="~/.npmrc", secret=SecretStr("registry=https://npm.x/\n//npm.x/:_authToken=t\n")
        ),
    )
    assert v.public == {"path": "~/.npmrc", "lines": 2, "note": None}
    assert [s.text for s in v.slots or ()] == ["file:~/.npmrc"]
    with pytest.raises(InvalidCredential, match="64 KB"):
        KINDS.validate(
            CredentialKind.FILE, Draft(name="~/big", secret=SecretStr("x" * (64 * 1024 + 1)))
        )


# ══════════════════════════════════════════ 生效


class _Row:
    def __init__(self, name: str) -> None:
        self.credential_uuid = uuid4()
        self.name = name


def test_own_credentials_override_shared_ones_slot_by_slot() -> None:
    mine_env, mine_ssh = _Row("GIT_AUTHOR_EMAIL"), _Row("我的 GitHub 密钥")
    shared_env, shared_ssh, shared_pip = _Row("GIT_AUTHOR_EMAIL"), _Row("公司"), _Row("PIP")
    own = [(mine_env, ["env:GIT_AUTHOR_EMAIL"]), (mine_ssh, ["ssh:github.com:22"])]
    shared = [
        (shared_env, ["env:GIT_AUTHOR_EMAIL"]),
        (shared_ssh, ["ssh:github.com:22", "ssh:git.corp:22"]),
        (shared_pip, ["env:PIP_INDEX_URL"]),
    ]
    merged = OverridePolicy.merge(own, shared, use_shared=True)  # type: ignore[arg-type]
    slots = {i.row.name: (i.source, i.slots) for i in merged.items}
    assert slots["GIT_AUTHOR_EMAIL"] == ("own", ("env:GIT_AUTHOR_EMAIL",))
    assert slots["公司"] == ("shared", ("ssh:git.corp:22",)), "只被覆盖一部分：剩下的槽照样用"
    assert slots["PIP"] == ("shared", ("env:PIP_INDEX_URL",))
    assert {(o.shared.name, o.by.name, o.full) for o in merged.overridden} == {
        ("GIT_AUTHOR_EMAIL", "GIT_AUTHOR_EMAIL", True),
        ("公司", "我的 GitHub 密钥", False),
    }
    alone = OverridePolicy.merge(own, shared, use_shared=False)  # type: ignore[arg-type]
    assert [i.source for i in alone.items] == ["own", "own"] and not alone.overridden


# ══════════════════════════════════════════ 下发：排布、打码


def _opened(kind: str, name: str, slots: list[str], secret: str | None, **public: Any) -> Opened:
    return Opened(
        OpenCredential(uuid7(), kind, name, 1, dict(public), SecretStr(secret) if secret else None),
        tuple(slots),
    )


def _key() -> str:
    return KeyPairGenerator().generate("t").unlocked().get_secret_value()


def _host_keys(e: SshEndpoint) -> HostKeys:
    pub = (
        ed25519.Ed25519PrivateKey.generate()
        .public_key()
        .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        .decode()
    )
    return HostKeys.of(e, [pub])


def test_ssh_layout_one_block_per_endpoint_and_skips_untrusted_hosts() -> None:
    corp, moved = SshEndpoint("git.corp", 2222), SshEndpoint("old.corp")
    a = _opened("ssh", "a", ["ssh:github.com:22", "ssh:git.corp:2222"], _key())
    b = _opened("ssh", "b", ["ssh:old.corp:22"], _key())
    github = SshEndpoint("github.com")
    known = {github: BuiltinSites.host_keys(github), corp: _host_keys(corp)}  # old.corp 身份变了
    files, include = SshHomeLayout.build([a, b], known)  # type: ignore[arg-type]
    names = {f.name for f in files}
    assert names == {"config", "known_hosts", f"key-{a.credential.credential_uuid.hex}"}
    config = next(f for f in files if f.name == "config").content.get_secret_value()
    assert 'Match host github.com exec "test %p = 22"' in config
    assert 'Match host git.corp exec "test %p = 2222"' in config
    assert "old.corp" not in config, "身份变了的主机这一轮不写"
    assert "IdentityFile /home/agent/.ssh/atlas/key-" in config
    known_hosts = next(f for f in files if f.name == "known_hosts").content.get_secret_value()
    assert "[git.corp]:2222 ssh-ed25519" in known_hosts and "github.com ssh-rsa" in known_hosts
    assert include == (".ssh/config", "Include /home/agent/.ssh/atlas/config")
    assert moved not in known
    assert SshHomeLayout.build([b], {}) == ((), None), "一把能用的都没有：整个目录删掉"


def test_tokens_follow_each_code_hosts_rules() -> None:
    gh = _opened(
        "token",
        "gh",
        ["http:github.com", "http:api.github.com"],
        " ghp_x ",
        code_hosts={"github.com": "github", "api.github.com": "github"},
    )
    gl = _opened("token", "gl", ["http:gitlab.corp"], "glpat", code_hosts={"gitlab.corp": "gitlab"})
    nexus = _opened("token", "nx", ["http:nexus.corp"], "nx", how="header", header="X-Api-Key")
    pwd = _opened("password", "pw", ["http:pypi.corp"], "p@ss", username="ci")
    bindings = EgressBindings.build([gh, gl, nexus, pwd])
    by_host = {h: b for b in bindings for h in b.hosts}
    git = by_host["github.com"]
    assert git.auth == "basic"
    assert base64.b64decode(git.secret.get_secret_value()) == b"x-access-token:ghp_x"
    assert by_host["api.github.com"].auth == "bearer"
    lab = by_host["gitlab.corp"]
    assert lab.auth == "custom_headers"
    assert [h for h, _ in lab.headers] == ["Authorization", "PRIVATE-TOKEN"]
    basic = lab.headers[0][1].get_secret_value()
    assert basic == "Basic " + base64.b64encode(b"oauth2:glpat").decode()
    assert by_host["nexus.corp"].auth == "api_key" and by_host["nexus.corp"].header == "X-Api-Key"
    assert base64.b64decode(by_host["pypi.corp"].secret.get_secret_value()) == b"ci:p@ss"
    # 名字各不相同（egress 按名字认），一台主机只有一个绑定
    assert len({b.name for b in bindings}) == len(bindings) == 5


def test_env_layout_and_the_env_file_keep_values_literal() -> None:
    env = EnvLayout.build(
        [
            _opened("env", "GIT_AUTHOR_NAME", ["env:GIT_AUTHOR_NAME"], None, value="周景行"),
            _opened("env", "MULTI", ["env:MULTI"], "line1\nline2 $HOME"),
            _opened("env", "QUOTE", ["env:QUOTE"], 'it\'s "ok"'),
        ]
    )
    body = env_file_body(env)
    assert "GIT_AUTHOR_NAME='周景行'\n" in body
    assert "MULTI='line1\nline2 $HOME'\n" in body, "单引号写法：原样、不展开 $"
    assert 'QUOTE="it\'s \\"ok\\""\n' in body
    with pytest.raises(UnwritableEnvValue):
        env_file_body(SandboxEnv({"X": SecretStr("it's $HOME")}))
    assert env_file_body(SandboxEnv()) == ""


def test_mask_covers_keys_files_and_secret_values_only() -> None:
    key = _key()
    body = [x for x in key.splitlines() if not x.startswith("-----") and len(x) >= 16]
    npmrc = "//npm.corp/:_authToken=npm_abcdefghijklmnop\nsave=true\n"
    mask = SecretMask.build(lines=[key, npmrc], values=["sk-secret-value-123", "short"])
    out = mask.redact(f"{key}\n{npmrc}\nSENTRY=sk-secret-value-123 ok short")
    assert all(line not in out for line in body)
    assert "npm_abcdefghijklmnop" not in out and "save=true" in out, "短行不比，免得误伤"
    assert "sk-secret-value-123" not in out and REDACTED in out
    assert out.endswith(" ok short"), "太短的值不遮"
    assert body[1] not in mask.redact(f"   2\t{body[1]}"), "加了行号也遮"
    assert SecretMask().redactor() is None


# ══════════════════════════════════════════ 下发：告诉模型有哪些凭据


def test_notice_lists_what_is_delivered_and_never_a_secret() -> None:
    """只给名字和用在哪：模型不知道平台放了凭据，就会自己去翻找（CLI 的自动模式会拦下）。"""
    corp, github = SshEndpoint("git.corp", 2222), SshEndpoint("github.com")
    key = _key()
    ssh = _opened("ssh", "公司 Gitea", ["ssh:git.corp:2222", "ssh:github.com:22"], key)
    moved = _opened("ssh", "旧主机", ["ssh:old.corp:22"], _key())
    token = _opened("token", "Gitea 令牌", ["http:git.corp"], "tok-secret-123", how="basic")
    pwd = _opened("password", "私服", ["http:pypi.corp"], "p@ss-secret", username="ci")
    dsn = _opened("env", "SENTRY_DSN", ["env:SENTRY_DSN"], "dsn-secret-value")
    author = _opened("env", "GIT_AUTHOR_NAME", ["env:GIT_AUTHOR_NAME"], None, value="周景行")
    npmrc = _opened("file", "~/.npmrc", ["file:~/.npmrc"], "//npm/:_authToken=npm_secret\n")
    notice = CredentialNotice.build([ssh, moved, token, pwd, dsn, author, npmrc], {corp, github})
    text = notice.render(egress=True, masked=True)
    assert text is not None
    assert "SSH 密钥「公司 Gitea」：连 git.corp:2222、github.com 时自动使用" in text
    assert "旧主机" not in text and "old.corp" not in text, "没写进 ~/.ssh 的（主机身份变了）不提"
    assert "令牌「Gitea 令牌」：HTTPS 访问 git.corp 时平台在出口自动带上认证" in text
    assert "账号密码「私服」：HTTPS 访问 pypi.corp" in text
    assert "环境变量 SENTRY_DSN、GIT_AUTHOR_NAME：" in text and "文件 ~/.npmrc：" in text
    assert "不要去翻找凭据" in text and REDACTED in text
    for secret in ("tok-secret-123", "p@ss-secret", "dsn-secret-value", "周景行", "npm_secret"):
        assert secret not in text
    assert all(line not in text for line in key.splitlines())


def test_notice_in_a_browser_sandbox_says_tokens_do_not_work_here() -> None:
    gh = _opened(
        "token",
        "GitHub",
        ["http:github.com", "http:api.github.com"],
        "ghp_x",
        code_hosts={"github.com": "github", "api.github.com": "github"},
    )
    text = CredentialNotice.build([gh], set()).render(egress=False, masked=False)
    assert text is not None
    assert "「GitHub」在这个沙箱里不生效" in text and "github.com、api.github.com" in text
    assert "出口自动带上" not in text
    # CLI 的模型看到的是原始输出：不说打码，只说回答里别写原文
    assert REDACTED not in text and "回答里不要写出凭据原文" in text
    assert CredentialNotice.build([], set()).render(egress=True, masked=True) is None
    untrusted = _opened("ssh", "x", ["ssh:old.corp:22"], _key())
    assert CredentialNotice.build([untrusted], set()).empty(), "一把能用的都没有：不写这一段"


async def test_native_system_prompt_carries_the_notice_only_with_a_sandbox() -> None:
    from atlas_engine.contracts.spec import AgentSpec, ModelSpec
    from langchain_core.messages import AIMessageChunk

    from tests.fakes import TurnModel
    from tests.graphs import run_agent

    class _Box:
        id = "b"

        def execute(self, command: str, **kw: Any) -> Any:
            raise NotImplementedError

        async def aexecute(self, command: str, **kw: Any) -> Any:
            raise NotImplementedError

    hint = "平台按「凭据管理」里的配置，这一轮已把下面的凭据放进沙箱"
    for sandbox, tools in ((_Box(), ("bash",)), (None, ())):
        spec = AgentSpec(
            slug="c",
            name="c",
            system_prompt="你是助手。",
            model=ModelSpec(model="m"),
            tool_names=tools,
        )
        model = TurnModel(scripts=[[AIMessageChunk(content="好")]])
        async for _ in run_agent(
            spec, model, run_id=uuid4(), input_content="hi", sandbox=sandbox, credentials=hint
        ):
            pass
        system = str(model.seen[0][0].content)
        assert (hint in system) is (sandbox is not None), "没有沙箱，凭据进不来，不写"


async def test_cli_gets_the_notice_after_the_other_system_prompt_sections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from atlas_agent.cli import capabilities as caps_mod
    from atlas_agent.credentials.delivery import TurnCredentials
    from atlas_agent.settings import get_settings

    token = _opened("token", "Gitea 令牌", ["http:git.corp"], "tok-secret-123", how="basic")
    turn = TurnCredentials(notice=CredentialNotice.build([token], set()))
    browser: list[Any] = [None]

    async def servers(*_a: Any) -> tuple[list[Any], list[Any], str]:
        return [], [], "## 可查的知识"

    async def plan(*_a: Any) -> Any:
        return browser[0]

    async def credentials(*_a: Any) -> TurnCredentials:
        return turn

    async def nothing(*_a: Any, **_k: Any) -> Any:
        return None

    cls = caps_mod.CliCapabilityAssembly
    monkeypatch.setattr(caps_mod.CliToolHandoff, "mcp_servers", servers)
    monkeypatch.setattr(cls, "_browser", plan)
    monkeypatch.setattr(cls, "_credentials", credentials)
    monkeypatch.setattr(cls, "_model", nothing)
    monkeypatch.setattr(caps_mod.ModelResolver, "sees_images", nothing)
    monkeypatch.setattr(caps_mod, "browser_hint", lambda *_a, **_k: "## 浏览器")
    assembly = cls(get_settings(), None)  # type: ignore[arg-type]
    monkeypatch.setattr(assembly._handoff, "mcp_servers", servers)
    segment = SimpleNamespace(spec=SimpleNamespace(model=SimpleNamespace(model="m"), tool_names=()))

    text = (await assembly.resolve(segment, None)).system_prompt_append  # type: ignore[arg-type]
    assert text is not None and text.startswith("## 可查的知识\n\n平台按「凭据管理」")
    assert "令牌「Gitea 令牌」：HTTPS 访问 git.corp 时平台在出口自动带上认证" in text
    assert REDACTED not in text, "CLI 的模型看到的是原始输出：不说打码"
    # 带浏览器的会话 Pod 不开凭据代理：令牌在那里不生效
    browser[0] = object()
    text = (await assembly.resolve(segment, None)).system_prompt_append  # type: ignore[arg-type]
    assert text is not None and "## 浏览器" in text and "「Gitea 令牌」在这个沙箱里不生效" in text


# ══════════════════════════════════════════ 基座：写进 HOME（execd 的文件接口语义）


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

    def remove(self, paths: list[str]) -> None:
        for p in paths:
            self.files.pop(p, None)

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


def _home(*names: str, placed: tuple[str, ...] = ()) -> HomeSecrets:
    return HomeSecrets(
        ".ssh/atlas",
        tuple(SecretFile(n, SecretStr(f"{n}-content")) for n in names),
        include=(".ssh/config", "Include /home/agent/.ssh/atlas/config"),
        placed=tuple(SecretFile(p, SecretStr(f"{p}-content")) for p in placed),
        manifest=".atlas/credential-files",
    )


def test_ssh_dir_is_replaced_whole_and_user_config_is_kept() -> None:
    fs = MemFiles()
    fs.upload("/home/agent/.ssh/config", b"Host mybox\n  User me\n")
    write_home_secrets(fs, "/home/agent", _home("key-a", "config"))
    assert fs.listing("/home/agent/.ssh/atlas/") == [
        "/home/agent/.ssh/atlas/config",
        "/home/agent/.ssh/atlas/key-a",
    ]
    assert fs.files["/home/agent/.ssh/atlas/key-a"][1] == 600
    config = fs.files["/home/agent/.ssh/config"][0].decode().splitlines()
    assert config == ["Include /home/agent/.ssh/atlas/config", "Host mybox", "  User me"]
    write_home_secrets(fs, "/home/agent", _home("key-b"))
    assert fs.listing("/home/agent/.ssh/atlas/") == ["/home/agent/.ssh/atlas/key-b"]
    assert not [d for d in fs.dirs if ".atlas." in d], "临时目录不留"
    write_home_secrets(fs, "/home/agent", _home())
    assert fs.listing("/home/agent/.ssh/") == ["/home/agent/.ssh/config"]


def test_a_concurrent_round_of_the_same_owner_wins_the_rename() -> None:
    fs = MemFiles()
    fs.race_on_rename = 1
    write_home_secrets(fs, "/home/agent", _home("key-a"))
    assert "/home/agent/.ssh/atlas" in fs.dirs
    assert not [d for d in fs.dirs if ".atlas." in d]


def test_placed_files_follow_the_manifest_round_after_round() -> None:
    fs = MemFiles()
    fs.upload("/tmp/home/.bashrc", b"mine")
    write_home_secrets(
        fs, "/home/agent", _home(placed=(".npmrc", ".kube/config")), files_home="/tmp/home"
    )
    assert fs.files["/tmp/home/.kube/config"] == (b".kube/config-content", 600)
    manifest = fs.files["/tmp/home/.atlas/credential-files"][0].decode().split()
    assert manifest == [".kube/config", ".npmrc"]
    # 下一轮停用了 kubeconfig：按清单删掉；别人的文件不碰
    write_home_secrets(fs, "/home/agent", _home(placed=(".npmrc",)), files_home="/tmp/home")
    assert "/tmp/home/.kube/config" not in fs.files and "/tmp/home/.npmrc" in fs.files
    assert fs.files["/tmp/home/.bashrc"][0] == b"mine"
    # 清单在沙箱里、智能体改得了：.. 和绝对路径不认
    fs.upload("/tmp/home/.atlas/credential-files", b".npmrc\n../../etc/passwd\n/etc/hosts\n")
    fs.upload("/etc/passwd", b"root")
    write_home_secrets(fs, "/home/agent", _home(), files_home="/tmp/home")
    assert fs.files["/etc/passwd"][0] == b"root"
    assert "/tmp/home/.npmrc" not in fs.files
    assert fs.files["/tmp/home/.atlas/credential-files"][0] == b""


# ══════════════════════════════════════════ 基座：Credential Vault


@pytest.fixture
def fake(tmp_path: Path) -> Iterator[FakeOpenSandbox]:
    f = FakeOpenSandbox(tmp_path)
    yield f
    f.close()


class Locator:
    def __init__(self, fake: FakeOpenSandbox) -> None:
        self.fake = fake
        self.boxes: dict[UUID, FakeSandbox] = {}

    def add(self, *, egress: bool = True, proxy: bool = True) -> tuple[UUID, FakeSandbox]:
        sid = uuid7()
        spec: dict[str, Any] = {"metadata": {"atlas.thread": str(sid)}}
        if egress:
            spec["networkPolicy"] = {"defaultAction": "allow"}
        if egress and proxy:
            spec["credentialProxy"] = {"enabled": True}
        self.boxes[sid] = self.fake.add(spec)
        return sid, self.boxes[sid]

    async def locate(self, sandbox_uuid: UUID) -> Endpoint:
        sb = self.boxes[sandbox_uuid]
        return Endpoint(
            f"http://{sb.id}.execd:18080", {"OPENSANDBOX-EGRESS-AUTH": f"egress-{sb.id}"}
        )


@pytest.fixture
def locator(fake: FakeOpenSandbox) -> Locator:
    return Locator(fake)


def _egress(fake: FakeOpenSandbox, locator: Locator, **kw: Any) -> OpenSandboxEgress:
    return OpenSandboxEgress(locator, transport=fake.async_transport, poll_s=0.01, **kw)


def _b(name: str, token: str = "t") -> CredentialBinding:
    return CredentialBinding.bearer(name, [f"{name}.example.com"], SecretStr(token))


async def test_bind_overwrites_the_whole_vault_every_time(
    fake: FakeOpenSandbox, locator: Locator
) -> None:
    sid, sb = locator.add()
    egress = _egress(fake, locator)
    await egress.bind(sid, [_b("a"), _b("b")])
    assert [b["name"] for b in sb.vault["bindings"]] == ["a", "b"]
    await egress.bind(sid, [_b("a", "rotated"), _b("c")])
    assert len(sb.vault_posts) == 1 and len(sb.vault_patches) == 1
    assert sorted(b["name"] for b in sb.vault["bindings"]) == ["a", "c"]
    values = {c["name"]: c["source"]["value"] for c in sb.vault["credentials"]}
    assert values == {"a": "rotated", "c": "t"}
    await egress.bind(sid, [])  # 空列表 = 清空
    assert sb.vault is None


def test_custom_headers_write_one_credential_per_header() -> None:
    b = CredentialBinding.custom_headers(
        "c-1",
        ["gitlab.corp"],
        [("Authorization", SecretStr("Basic x")), ("PRIVATE-TOKEN", SecretStr("glpat"))],
    )
    body = vault_body([b, _b("n")])
    assert [c["name"] for c in body["credentials"]] == ["c-1-0", "c-1-1", "n"]
    assert body["bindings"][0]["auth"] == {
        "type": "customHeaders",
        "headers": [
            {"name": "Authorization", "credential": "c-1-0"},
            {"name": "PRIVATE-TOKEN", "credential": "c-1-1"},
        ],
    }
    assert "glpat" not in repr(b)


async def test_bind_waits_for_egress_but_not_for_a_sandbox_without_the_proxy(
    fake: FakeOpenSandbox, locator: Locator
) -> None:
    sid, sb = locator.add()
    fake.break_execd(3)  # egress 晚于主容器起来：先连不上几次
    await _egress(fake, locator).bind(sid, [_b("a")])
    assert sb.vault is not None
    # 建的时候没开凭据代理：egress 回 412，重试也没用，马上报出来
    old, _ = locator.add(proxy=False)
    with pytest.raises(CredentialProxyOff):
        await _egress(fake, locator, ready_timeout_s=30).bind(old, [])
    sid2, _ = locator.add(egress=False)  # 没有 sidecar：等满时限报错
    with pytest.raises(EgressError, match="没有就绪"):
        await _egress(fake, locator, ready_timeout_s=0.05).bind(sid2, [_b("a")])


async def test_update_policy_puts_an_explicit_default(
    fake: FakeOpenSandbox, locator: Locator
) -> None:
    sid, sb = locator.add()
    await _egress(fake, locator).update_policy(sid, NetworkPolicy.deny_all().allowing("pypi.org"))
    assert sb.policy == {
        "defaultAction": "deny",
        "egress": [{"action": "allow", "target": "pypi.org"}],
    }
