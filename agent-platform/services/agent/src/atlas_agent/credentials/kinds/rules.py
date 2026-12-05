"""五种凭据的规则（策略 KindRule）：校验、拆成公开信息和原文、算占的槽。

纯计算：不查库、不连网、不调 KMS。网站存不存在、主机公钥由网站领域管，槽有没有被占由凭据库管。
"""

from __future__ import annotations

import posixpath
import re
from typing import Any, Protocol

from pydantic import SecretStr

from ...errors import AppError
from ..sites.values import Site
from .openssh import OpenSshPrivateKey
from .values import CredentialKind, Current, DeliveryRoute, Draft, Slot, Validated

__all__ = [
    "RULES",
    "EnvRule",
    "FileRule",
    "InvalidCredential",
    "KindRule",
    "PasswordRule",
    "SshKeyRule",
    "TokenRule",
    "guess_secret",
    "normalize_path",
]

_NAME_MAX = 128


class InvalidCredential(AppError):
    """填的内容不合格。message 直接给用户看。"""

    status_code = 400
    kind = "invalid_credential"


class KindRule(Protocol):
    route: DeliveryRoute

    def validate(self, draft: Draft, current: Current | None) -> Validated: ...


def _name(raw: str | None, current: Current | None, *, default: str = "") -> str:
    name = " ".join((raw if raw is not None else (current.name if current else default)).split())
    if not name:
        raise InvalidCredential("名称要填")
    if len(name) > _NAME_MAX:
        raise InvalidCredential(f"名称最多 {_NAME_MAX} 个字")
    return name


def _sites(draft: Draft, current: Current | None) -> tuple[Site, ...] | None:
    """None = 修改时没改网站（沿用现在的槽）。"""
    if draft.sites is None:
        if current is None:
            raise InvalidCredential("至少选一个网站")
        return None
    if not draft.sites:
        raise InvalidCredential("至少选一个网站")
    return tuple({s.site_id: s for s in draft.sites}.values())


def _secret(draft: Draft, current: Current | None, what: str) -> SecretStr | None:
    """新建必须有原文；修改时不填 = 不改。"""
    if draft.secret is not None and draft.secret.get_secret_value().strip():
        return draft.secret
    if current is None:
        raise InvalidCredential(f"{what}要填")
    return None


def _tail(secret: SecretStr) -> str:
    value = secret.get_secret_value().strip()
    return value[-4:] if len(value) >= 12 else ""


def _single_line(secret: SecretStr, what: str) -> SecretStr:
    value = secret.get_secret_value().strip()
    if any(ch in value for ch in "\r\n\x00"):
        raise InvalidCredential(f"{what}只能是一行")
    return SecretStr(value)


def _http_slots(sites: tuple[Site, ...]) -> tuple[Slot, ...]:
    slots: dict[str, Slot] = {}
    for site in sites:
        if not site.http_hosts:
            raise InvalidCredential(f"{site.name} 没有网址，令牌和账号密码用不了它")
        for host in site.http_hosts:
            slots.setdefault(host, Slot.http(host))
    return tuple(slots.values())


class SshKeyRule:
    """用于至少一个网站；粘贴的私钥交给 OpenSshPrivateKey 解析；每个网站占 ssh:主机:端口。

    修改只能改名称和网站：换钥匙删掉重新添加（平台生成的可以「更换密钥」）。
    """

    route = DeliveryRoute.HOME_FILE

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        sites = _sites(draft, current)
        if current is not None:
            if draft.secret is not None:
                raise InvalidCredential("SSH 密钥不能改私钥：删掉重新添加，或者更换平台生成的密钥")
            return Validated(
                name=_name(draft.name, current),
                public={},
                slots=self.slots(sites) if sites is not None else None,
                sites=tuple(s.site_id for s in sites) if sites is not None else None,
            )
        if draft.secret is None:
            raise InvalidCredential("请粘贴私钥")
        key = OpenSshPrivateKey.parse(draft.secret.get_secret_value(), draft.passphrase)
        assert sites is not None
        return self.of_key(key, sites, name=draft.name, source="import")

    def of_key(
        self, key: OpenSshPrivateKey, sites: tuple[Site, ...], *, name: str | None, source: str
    ) -> Validated:
        default = key.comment or f"{key.key_type} 密钥"
        return Validated(
            name=_name(name or None, None, default=default),
            public={
                "key_type": key.key_type,
                "fingerprint": key.fingerprint,
                "public_key": key.public_key,
                "source": source,
            },
            slots=self.slots(sites),
            sites=tuple(s.site_id for s in sites),
            secret=key.unlocked(),
        )

    @staticmethod
    def slots(sites: tuple[Site, ...]) -> tuple[Slot, ...]:
        slots: dict[str, Slot] = {}
        for site in sites:
            if site.ssh is None:
                raise InvalidCredential(f"{site.name} 没有 SSH 地址，SSH 密钥用不了它")
            slot = Slot.ssh(site.ssh)
            slots.setdefault(slot.text, slot)
        return tuple(slots.values())


#: 自定义请求头不能用的（egress 也拒收）
_RESERVED_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "content-type",
        "transfer-encoding",
        "connection",
        "upgrade",
        "te",
        "trailer",
        "proxy-authorization",
        "proxy-authenticate",
        "forwarded",
        "x-forwarded-for",
    }
)
_HEADER = re.compile(r"^[A-Za-z0-9!#$%&'*+\-.^_`|~]{1,64}$")
_HOWS = ("bearer", "basic", "header")


class TokenRule:
    """用于至少一个网站，每台主机占 http:主机。代码托管网站（GitHub、GitLab）按它的规矩带，不用选；
    其他网站选 Bearer、用户名加令牌，或者自定义请求头。"""

    route = DeliveryRoute.EGRESS

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        sites = _sites(draft, current)
        secret = _secret(draft, current, "令牌")
        public: dict[str, Any] = {}
        if secret is not None:
            secret = _single_line(secret, "令牌")
            public["tail"] = _tail(secret)
        if sites is not None:
            public["code_hosts"] = {
                host: site.code_host.value
                for site in sites
                if site.code_host is not None
                for host in site.http_hosts
            }
            if any(site.code_host is None for site in sites):
                public |= self._how(draft, current)
            else:
                public |= {"how": None, "username": None, "header": None}
        elif draft.how is not None or draft.username is not None or draft.header is not None:
            public |= self._how(draft, current)
        return Validated(
            name=_name(draft.name, current),
            public=public,
            slots=_http_slots(sites) if sites is not None else None,
            sites=tuple(s.site_id for s in sites) if sites is not None else None,
            secret=secret,
        )

    @staticmethod
    def _how(draft: Draft, current: Current | None) -> dict[str, Any]:
        old = current.public if current else {}
        how = draft.how or old.get("how") or "bearer"
        if how not in _HOWS:
            raise InvalidCredential("带法只能是 Bearer、用户名加令牌、自定义请求头")
        out: dict[str, Any] = {"how": how, "username": None, "header": None}
        if how == "basic":
            username = (draft.username if draft.username is not None else old.get("username")) or ""
            if not username.strip() or ":" in username:
                raise InvalidCredential("用户名加令牌：要填用户名（不能带冒号）")
            out["username"] = username.strip()
        if how == "header":
            header = (draft.header if draft.header is not None else old.get("header")) or ""
            header = header.strip()
            if not _HEADER.match(header) or header.lower() in _RESERVED_HEADERS:
                raise InvalidCredential(f"请求头名不合法：{header!r}")
            out["header"] = header
        return out


class PasswordRule:
    """只用于一个网站，占 http:主机；按 Basic 带。"""

    route = DeliveryRoute.EGRESS

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        sites = _sites(draft, current)
        if sites is not None and len(sites) != 1:
            raise InvalidCredential("账号密码只能用于一个网站")
        secret = _secret(draft, current, "密码")
        if secret is not None:
            secret = _single_line(secret, "密码")
        old = current.public if current else {}
        username = (draft.username if draft.username is not None else old.get("username")) or ""
        username = username.strip()
        if not username or ":" in username:
            raise InvalidCredential("要填用户名（不能带冒号）")
        return Validated(
            name=_name(draft.name, current),
            public={"username": username},
            slots=_http_slots(sites) if sites is not None else None,
            sites=tuple(s.site_id for s in sites) if sites is not None else None,
            secret=secret,
        )


_ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
#: 系统和平台自己的变量：改了会让沙箱或 CLI 跑不起来，或者绕开平台的设置
_RESERVED_ENV = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "PWD",
        "OLDPWD",
        "LANG",
        "LC_ALL",
        "TERM",
        "HOSTNAME",
        "TMPDIR",
        "TZ",
        "LD_PRELOAD",
        "LD_LIBRARY_PATH",
        "SSL_CERT_FILE",
        "REQUESTS_CA_BUNDLE",
        "NODE_EXTRA_CA_CERTS",
        "GIT_SSL_CAINFO",
        "CURL_CA_BUNDLE",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "CLAUDE_CONFIG_DIR",
    }
)
_RESERVED_ENV_PREFIXES = ("EXECD_", "OPENSANDBOX_", "ATLAS_", "ANTHROPIC_")
#: 名字像机密的，默认勾上「机密」
_SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|APIKEY|API_KEY|_KEY$|CREDENTIAL")
_ENV_VALUE_MAX = 32 * 1024


def guess_secret(name: str) -> bool:
    return bool(_SECRET_NAME.search(name))


class EnvRule:
    """变量名只能大写字母、数字、下划线，不以数字开头，也不能是 PATH、HOME 这类系统变量；
    占 env:变量名。非机密的值放公开信息，不加密。"""

    route = DeliveryRoute.ENV

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        name = (draft.name if draft.name is not None else (current.name if current else "")).strip()
        if not _ENV_NAME.match(name):
            raise InvalidCredential("变量名只能用大写字母、数字和下划线，且不以数字开头")
        if name in _RESERVED_ENV or name.startswith(_RESERVED_ENV_PREFIXES):
            raise InvalidCredential(f"{name} 是系统或平台自己的变量，不能在这里设")
        old = current.public if current else {}
        was_secret = bool(old.get("secret"))
        secret_flag = draft.secret_flag
        if secret_flag is None:
            secret_flag = was_secret if current else guess_secret(name)
        value = draft.secret.get_secret_value() if draft.secret is not None else None
        if value is None and current is None:
            raise InvalidCredential("值要填")
        if value is None and not secret_flag and was_secret:
            raise InvalidCredential("改成非机密要重新填值")
        if value is None and secret_flag and not was_secret:
            value = str(old.get("value") or "")  # 非机密改成机密：把原来的值收进密文
        if value is not None:
            if len(value.encode()) > _ENV_VALUE_MAX:
                raise InvalidCredential("值太长（最多 32 KB）")
            if "\x00" in value:
                raise InvalidCredential("值里不能有 NUL 字符")
            if "'" in value and "$" in value:
                raise InvalidCredential("值里不能同时有单引号和 $（写不进命令环境）")
        public: dict[str, Any] = {"secret": secret_flag}
        if secret_flag:
            public["value"] = None
            if value is not None:
                public["tail"] = _tail(SecretStr(value))
        else:
            public |= {"value": value, "tail": None}
        return Validated(
            name=name,
            public=public,
            slots=(Slot.env(name),),
            secret=SecretStr(value) if secret_flag and value is not None else None,
            clear_secret=not secret_flag,
        )


#: 平台自己的目录：每轮整份覆盖，用户文件放进去会被冲掉
_PLATFORM_PATHS = ("~/.ssh/atlas", "~/.atlas")
_FILE_MAX = 64 * 1024


def normalize_path(raw: str) -> str:
    """~/ 下的路径，规范化后不能跳出 HOME、不能是平台目录。"""
    path = (raw or "").strip()
    if not path.startswith("~/"):
        raise InvalidCredential("路径要以 ~/ 开头")
    rest = path[2:]
    if not rest or rest.endswith("/") or "\x00" in rest or "\n" in rest:
        raise InvalidCredential("路径不合法")
    parts = rest.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise InvalidCredential("路径里不能有 .、.. 或连续的 /")
    normal = "~/" + posixpath.normpath(rest)
    if len(normal) > 256:
        raise InvalidCredential("路径太长")
    for reserved in _PLATFORM_PATHS:
        if normal == reserved or normal.startswith(reserved + "/"):
            raise InvalidCredential(f"{reserved} 是平台自己用的目录，不能放文件")
    return normal


class FileRule:
    """路径必须在 ~/ 下；内容不超过 64 KB；占 file:路径。公开信息：路径、行数、备注。"""

    route = DeliveryRoute.HOME_FILE

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        path = normalize_path(
            draft.name if draft.name is not None else (current.name if current else "")
        )
        secret = _secret(draft, current, "文件内容")
        old = current.public if current else {}
        public: dict[str, Any] = {"path": path}
        if secret is not None:
            content = secret.get_secret_value()
            if len(content.encode()) > _FILE_MAX:
                raise InvalidCredential("文件太大（最多 64 KB）")
            public["lines"] = len(content.splitlines())
        note = draft.note if draft.note is not None else old.get("note")
        public["note"] = " ".join((note or "").split())[:128] or None
        return Validated(name=path, public=public, slots=(Slot.file(path),), secret=secret)


RULES: dict[CredentialKind, KindRule] = {
    CredentialKind.SSH: SshKeyRule(),
    CredentialKind.TOKEN: TokenRule(),
    CredentialKind.PASSWORD: PasswordRule(),
    CredentialKind.ENV: EnvRule(),
    CredentialKind.FILE: FileRule(),
}
