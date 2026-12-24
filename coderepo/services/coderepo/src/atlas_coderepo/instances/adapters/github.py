"""GitHubHost：GitHub 组织，REST API，组织安装的 GitHub App。

    认证     用 App 私钥签 JWT（RS256，10 分钟）→ 换安装令牌（1 小时，进程内缓存到快过期）
    账号     组织成员；不能建用户，只能邀请已有账号进组织（再看时查邀请状态）；
             不能停用，只能移出组织
    公钥     不能代管：GitHub 只能给令牌所属用户自己加公钥
    项目     组织的仓库；不能按某人的身份筛（没有 sudo）
    成员     协作者 affiliation=all 是有效权限，direct 是直接授权；团队 = 共享；组织 Owner = 继承

★ App 的令牌不挂在某个人身上，管理员离职不会让实例失联。App 要的权限：组织 Members 读写（邀请）、
  仓库 Administration 读写（协作者）、Metadata 只读。
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any, ClassVar
from urllib.parse import quote, urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from ...errors import Conflict, Invalid, NotFound
from ..host import (
    PROJECTS_PAGE,
    HostGroup,
    HostInfo,
    HostKey,
    HostMember,
    HostProject,
    HostProjects,
    HostShare,
    HostUser,
    HostUserPage,
    InviteState,
    ProjectKind,
    ProjectRef,
    UserSpec,
)
from ..kinds import Capability, HostKind
from .base import HttpHost, error_text

__all__ = ["GitHubHost", "GitHubTokenCache", "github_api_url", "github_org"]

#: 仓库权限：GitHub 接口里的叫法 ↔ 角色（原生叫法，role_name）
_PERMISSION_OF = {
    "read": "pull",
    "triage": "triage",
    "write": "push",
    "maintain": "maintain",
    "admin": "admin",
}
_ROLE_OF = {v: k for k, v in _PERMISSION_OF.items()}
#: App 必须有的安装权限
_REQUIRED = {"members": "write", "administration": "write"}


def github_org(base_url: str) -> str:
    """https://github.com/company-org → company-org。"""
    path = urlsplit(base_url).path.strip("/")
    if not path or "/" in path:
        raise Invalid("BAD_GITHUB_URL", "GitHub 实例的地址要写成 https://github.com/{组织}")
    return path


def github_api_url(base_url: str) -> str:
    host = urlsplit(base_url).hostname or "github.com"
    return "https://api.github.com" if host == "github.com" else f"https://{host}/api/v3"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def app_jwt(app_id: int, private_key_pem: str, now: float | None = None) -> str:
    """App 自己的身份：RS256 签的 JWT，有效 9 分钟。

    GitHub 上限 10 分钟；签发时间往前拨 60 秒，抵掉时钟偏差。"""
    try:
        key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
    except (ValueError, TypeError) as exc:
        raise Invalid(
            "BAD_GITHUB_KEY", "GitHub App 的私钥读不出来：要 PEM 格式的 RSA 私钥"
        ) from exc
    if not isinstance(key, rsa.RSAPrivateKey):
        raise Invalid("BAD_GITHUB_KEY", "GitHub App 的私钥要是 RSA 私钥")
    issued = int(now if now is not None else time.time()) - 60
    header = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"iat": issued, "exp": issued + 540, "iss": str(app_id)}).encode())
    signing_input = f"{header}.{payload}".encode()
    signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{payload}.{_b64(signature)}"


@dataclass
class GitHubTokenCache:
    """安装令牌：（App, 安装号）→ (过期时刻, 令牌)。进程内，不进库。"""

    rows: dict[tuple[int, int], tuple[float, str]] = field(default_factory=dict)

    def get(self, key: tuple[int, int]) -> str | None:
        hit = self.rows.get(key)
        return hit[1] if hit and hit[0] > time.monotonic() else None

    def put(self, key: tuple[int, int], token: str, ttl: float) -> None:
        self.rows[key] = (time.monotonic() + ttl, token)


def _user(u: dict[str, Any]) -> HostUser:
    return HostUser(
        id=str(u["id"]),
        username=str(u.get("login") or ""),
        name=str(u.get("name") or ""),
        email=u.get("email") or None,
    )


class GitHubHost(HttpHost):
    kind = HostKind.GITHUB

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        base_url: str,
        app_id: int,
        installation_id: int,
        private_key: str,
        tokens: GitHubTokenCache | None = None,
        **kw: Any,
    ) -> None:
        super().__init__(http, api_url=github_api_url(base_url), **kw)
        self.base_url = base_url.rstrip("/")
        self.org = github_org(base_url)
        self._app_id = app_id
        self._installation_id = installation_id
        self._private_key = private_key
        self._tokens = tokens or GitHubTokenCache()

    _ACCEPT: ClassVar[dict[str, str]] = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    def _rate_limited(self, r: httpx.Response) -> bool:
        return r.status_code == 429 or (
            r.status_code == 403 and r.headers.get("x-ratelimit-remaining") == "0"
        )

    def _app_auth(self) -> dict[str, str]:
        return {
            **self._ACCEPT,
            "Authorization": f"Bearer {app_jwt(self._app_id, self._private_key)}",
        }

    async def _auth_headers(self) -> dict[str, str]:
        key = (self._app_id, self._installation_id)
        token = self._tokens.get(key)
        if token is None:
            r = await self.request(
                "POST",
                f"/app/installations/{self._installation_id}/access_tokens",
                auth=self._app_auth(),
            )
            if r.status_code == 404:
                raise NotFound(
                    "GITHUB_INSTALLATION_NOT_FOUND", "GitHub 上没有这个 App 安装：检查安装号"
                )
            if r.status_code >= 400:
                raise self.rejected(r)
            token = str(r.json()["token"])
            # 1 小时有效，提前 5 分钟换
            self._tokens.put(key, token, 55 * 60)
        return {**self._ACCEPT, "Authorization": f"Bearer {token}"}

    async def _login(self, user_id: str) -> str:
        u = await self.user(user_id)
        if u is None:
            raise NotFound("REMOTE_USER_NOT_FOUND", "GitHub 上没有这个用户")
        return u.username

    async def _repo(self, ref: ProjectRef) -> dict[str, Any]:
        if ref.kind is not ProjectKind.PROJECT:
            raise NotFound("NOT_FOUND_ON_INSTANCE", "GitHub 只有仓库，没有群组")
        return dict(await self.get_json(f"/repositories/{quote(ref.id, safe='')}"))

    # ── 连接

    async def info(self) -> HostInfo:
        r = await self.request(
            "GET", f"/app/installations/{self._installation_id}", auth=self._app_auth()
        )
        if r.status_code == 404:
            raise NotFound(
                "GITHUB_INSTALLATION_NOT_FOUND", "GitHub 上没有这个 App 安装：检查安装号"
            )
        if r.status_code >= 400:
            raise self.rejected(r)
        inst = r.json()
        account = (inst.get("account") or {}).get("login") or ""
        perms = inst.get("permissions") or {}
        problems = []
        if account.lower() != self.org.lower():
            problems.append(f"这个 App 安装在 {account} 上，不是组织 {self.org}")
        for name, need in _REQUIRED.items():
            if perms.get(name) != need:
                problems.append(f"App 缺「{name}」{need} 权限")
        # 顺便换一次安装令牌：私钥不对这里就失败
        await self._auth_headers()
        host = urlsplit(self.base_url).hostname or "github.com"
        return HostInfo(
            kind=self.kind,
            version=f"GitHub 组织 {self.org}",
            holder=f"App {inst.get('app_slug') or self._app_id}",
            is_admin=not problems,
            scopes=sorted(f"{k}:{v}" for k, v in perms.items()),
            ssh_endpoint=f"{host}:22",
            problems=problems,
        )

    # ── 账号

    async def users(self, page: int = 1, q: str | None = None) -> HostUserPage:
        # 组织成员没有搜索接口：取回来再筛
        rows = await self.page(f"/orgs/{self.org}/members", page=page)
        users = [_user(u) for u in rows]
        if q:
            users = [u for u in users if q.lower() in u.username.lower()]
        return HostUserPage(users, more=len(rows) >= self.max_per_page)

    async def user(self, user_id: str) -> HostUser | None:
        r = await self.request("GET", f"/user/{quote(user_id, safe='')}")
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise self.rejected(r)
        return _user(r.json())

    async def create_user(self, spec: UserSpec) -> HostUser:
        raise self._unsupported(Capability.CREATE_USER)

    async def block_user(self, user_id: str) -> None:
        raise self._unsupported(Capability.BLOCK_USER)

    async def invite(self, username: str) -> HostUser:
        r = await self.request("GET", f"/users/{quote(username, safe='')}")
        if r.status_code == 404:
            raise NotFound("REMOTE_USER_NOT_FOUND", f"GitHub 上没有用户 {username}：请对方先注册")
        if r.status_code >= 400:
            raise self.rejected(r)
        user = _user(r.json())
        r = await self.request(
            "POST",
            f"/orgs/{self.org}/invitations",
            json={"invitee_id": int(user.id), "role": "direct_member"},
        )
        if r.status_code == 422:
            # 已经是成员、或已经邀请过：都按成功处理
            text = error_text(r).lower()
            if "already" not in text:
                raise Invalid("INSTANCE_REJECTED", f"GitHub 拒绝了邀请：{error_text(r)}")
        elif r.status_code >= 400:
            raise self.rejected(r)
        return user

    async def invite_state(self, user_id: str) -> InviteState:
        login = await self._login(user_id)
        r = await self.request("GET", f"/orgs/{self.org}/memberships/{quote(login, safe='')}")
        if r.status_code == 404:
            return InviteState.GONE
        if r.status_code >= 400:
            raise self.rejected(r)
        return InviteState.ACCEPTED if r.json().get("state") == "active" else InviteState.PENDING

    # ── 公钥：GitHub 不能代管

    async def keys(self, user_id: str) -> list[HostKey]:
        raise self._unsupported(Capability.MANAGE_KEYS)

    async def add_key(self, user_id: str, title: str, key: str) -> HostKey:
        raise self._unsupported(Capability.MANAGE_KEYS)

    async def delete_key(self, user_id: str, key_id: str) -> None:
        raise self._unsupported(Capability.MANAGE_KEYS)

    # ── 项目

    async def projects(
        self,
        kind: ProjectKind,
        page: int = 1,
        q: str | None = None,
        manageable_by: str | None = None,
    ) -> HostProjects:
        if manageable_by:
            raise self._unsupported(Capability.FILTER_BY_USER)
        if kind is ProjectKind.GROUP:
            return HostProjects([], has_more=False)
        if q:
            rows = await self.page(
                "/search/repositories",
                {"q": f"{q} in:name org:{self.org}"},
                page=page,
                per_page=PROJECTS_PAGE,
            )
        else:
            rows = await self.page(
                f"/orgs/{self.org}/repos",
                {"sort": "full_name", "type": "all"},
                page=page,
                per_page=PROJECTS_PAGE,
            )
        return HostProjects([self._project(p) for p in rows], len(rows) >= PROJECTS_PAGE)

    @staticmethod
    def _project(p: dict[str, Any]) -> HostProject:
        return HostProject(
            ref=ProjectRef(ProjectKind.PROJECT, str(p["id"])),
            path=str(p.get("full_name") or ""),
            name=str(p.get("name") or ""),
            description=str(p.get("description") or ""),
            web_url=str(p.get("html_url") or ""),
        )

    async def project(self, ref: ProjectRef) -> HostProject:
        repo = await self._repo(ref)
        shares = [
            HostShare(
                group_id=str(t.get("slug")),
                path=f"{self.org}/{t.get('slug')}",
                max_role=_ROLE_OF.get(str(t.get("permission")), "read"),
            )
            for t in await self.all_pages(f"/repos/{repo['full_name']}/teams")
        ]
        base = self._project(repo)
        return HostProject(
            ref=base.ref,
            path=base.path,
            name=base.name,
            description=base.description,
            web_url=base.web_url,
            # 组织 Owner 对所有仓库都是管理（「继承自组织」）
            ancestors=[HostGroup(id=f"org:{self.org}", path=self.org)],
            shares=shares,
        )

    # ── 成员

    @staticmethod
    def _member(c: dict[str, Any]) -> HostMember:
        role = str(c.get("role_name") or "")
        if role not in _PERMISSION_OF:
            perms = c.get("permissions") or {}
            role = next(
                (
                    r
                    for r in ("admin", "maintain", "write", "triage", "read")
                    if perms.get(_PERMISSION_OF[r])
                ),
                "read",
            )
        return HostMember(str(c["id"]), str(c.get("login") or ""), role)

    async def members(self, ref: ProjectRef, *, effective: bool) -> list[HostMember]:
        repo = await self._repo(ref)
        rows = await self.all_pages(
            f"/repos/{repo['full_name']}/collaborators",
            {"affiliation": "all" if effective else "direct"},
        )
        return [self._member(c) for c in rows]

    async def group_members(self, group_id: str, *, effective: bool = False) -> list[HostMember]:
        if group_id.startswith("org:"):
            rows = await self.all_pages(f"/orgs/{self.org}/members", {"role": "admin"})
            return [HostMember(str(u["id"]), str(u.get("login") or ""), "admin") for u in rows]
        team = await self.get_json(f"/orgs/{self.org}/teams/{quote(group_id, safe='')}")
        role = _ROLE_OF.get(str(team.get("permission")), "read")
        rows = await self.all_pages(f"/orgs/{self.org}/teams/{quote(group_id, safe='')}/members")
        return [HostMember(str(u["id"]), str(u.get("login") or ""), role) for u in rows]

    async def member(
        self, ref: ProjectRef, user_id: str, *, effective: bool = True
    ) -> HostMember | None:
        repo = await self._repo(ref)
        if not effective:
            for m in await self.members(ref, effective=False):
                if m.user_id == user_id:
                    return m
            return None
        login = await self._login(user_id)
        r = await self.request(
            "GET", f"/repos/{repo['full_name']}/collaborators/{quote(login, safe='')}/permission"
        )
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise self.rejected(r)
        body = r.json()
        role = str(body.get("role_name") or "")
        if body.get("permission") == "none" or role not in _PERMISSION_OF:
            return None
        return HostMember(user_id, login, role)

    async def put_member(
        self, ref: ProjectRef, user_id: str, role: str, expires_on: date | None
    ) -> None:
        if role not in _PERMISSION_OF:
            raise Invalid("UNKNOWN_ROLE", f"GitHub 没有这个仓库角色：{role}")
        repo = await self._repo(ref)
        login = await self._login(user_id)
        r = await self.request(
            "PUT",
            f"/repos/{repo['full_name']}/collaborators/{quote(login, safe='')}",
            json={"permission": _PERMISSION_OF[role]},
        )
        if r.status_code >= 400:
            raise self.rejected(r)

    async def remove_member(self, ref: ProjectRef, user_id: str) -> None:
        repo = await self._repo(ref)
        login = await self._login(user_id)
        if await self.member(ref, user_id, effective=False) is None:
            raise Conflict(
                "NOT_DIRECT_MEMBER",
                "他不是这个仓库的直接协作者：团队、组织来的权限要到 GitHub 组织上改",
            )
        r = await self.request(
            "DELETE", f"/repos/{repo['full_name']}/collaborators/{quote(login, safe='')}"
        )
        if r.status_code >= 400 and r.status_code != 404:
            raise self.rejected(r)
