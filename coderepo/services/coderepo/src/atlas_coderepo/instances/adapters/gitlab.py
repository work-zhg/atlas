"""GitLabHost：自建 GitLab，REST v4，管理员令牌（要带 api 和 sudo）。

    账号     /users（管理员看得到邮箱、状态、是否外部用户）；
             建用户 external、随机密码、免邮件确认；block
    公钥     /users/:id/keys（管理员能给任何用户加）；/keys?fingerprint= 查一把公钥挂在谁身上
    项目     /projects、/groups；按某人筛「能管成员的」用 Sudo 头 + min_access_level=40
    成员     /members/all 是 GitLab 算好的有效成员（含继承、群组共享）；/members 是直接成员；带到期

★ 只接自建 GitLab，不接 GitLab.com：它不能用接口建用户，群组令牌也不能给用户加公钥。
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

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
    ProjectKind,
    ProjectRef,
    UserSpec,
)
from ..kinds import HostKind
from .base import HttpHost, error_text

__all__ = ["GITLAB_LEVELS", "GitLabHost"]

logger = logging.getLogger(__name__)

#: GitLab 的 access_level ↔ 角色（原生叫法）
GITLAB_LEVELS = {
    5: "minimal_access",
    10: "guest",
    15: "planner",
    20: "reporter",
    30: "developer",
    40: "maintainer",
    50: "owner",
}
_LEVEL_OF = {v: k for k, v in GITLAB_LEVELS.items()}
#: 能管成员的那一级（维护者）
MANAGE_LEVEL = 40
_BLOCKED_STATES = {"blocked", "ldap_blocked", "deactivated", "banned", "blocked_pending_approval"}


def role_of(level: int) -> str:
    return GITLAB_LEVELS.get(level) or GITLAB_LEVELS[max(k for k in GITLAB_LEVELS if k <= level)]


def level_of(role: str) -> int:
    try:
        return _LEVEL_OF[role]
    except KeyError as exc:
        raise Invalid("UNKNOWN_ROLE", f"GitLab 没有这个角色：{role}") from exc


def _date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _user(u: dict[str, Any]) -> HostUser:
    return HostUser(
        id=str(u["id"]),
        username=str(u.get("username") or ""),
        name=str(u.get("name") or ""),
        email=u.get("email") or u.get("public_email") or None,
        blocked=str(u.get("state") or "active") in _BLOCKED_STATES,
        external=bool(u.get("external")),
    )


def _member(m: dict[str, Any]) -> HostMember:
    return HostMember(
        user_id=str(m["id"]),
        username=str(m.get("username") or ""),
        role=role_of(int(m.get("access_level") or 0)),
        expires_on=_date(m.get("expires_at")),
        blocked=str(m.get("state") or "active") in _BLOCKED_STATES,
    )


def _ssh_endpoint(ssh_url: str | None, fallback_host: str) -> str:
    """git@host:group/p.git → host:22；ssh://git@host:2222/group/p.git → host:2222。"""
    if ssh_url:
        if ssh_url.startswith("ssh://"):
            parts = urlsplit(ssh_url)
            if parts.hostname:
                return f"{parts.hostname}:{parts.port or 22}"
        elif "@" in ssh_url and ":" in ssh_url:
            host = ssh_url.split("@", 1)[1].split(":", 1)[0]
            if host:
                return f"{host}:22"
    return f"{fallback_host}:22"


class GitLabHost(HttpHost):
    kind = HostKind.GITLAB

    def __init__(self, http: httpx.AsyncClient, *, base_url: str, token: str, **kw: Any) -> None:
        super().__init__(http, api_url=f"{base_url.rstrip('/')}/api/v4", **kw)
        self.base_url = base_url.rstrip("/")
        self._token = token

    async def _auth_headers(self) -> dict[str, str]:
        return {"PRIVATE-TOKEN": self._token}

    @staticmethod
    def _base(ref: ProjectRef) -> str:
        return (
            f"/{'groups' if ref.kind is ProjectKind.GROUP else 'projects'}/{quote(ref.id, safe='')}"
        )

    # ── 连接

    async def info(self) -> HostInfo:
        version = await self.get_json("/version")
        me = await self.get_json("/user")
        scopes: list[str] | None = None
        expires: date | None = None
        r = await self.request("GET", "/personal_access_tokens/self")
        if r.status_code < 400:
            body = r.json()
            scopes = list(body.get("scopes") or [])
            expires = _date(body.get("expires_at"))
        # SSH 地址从任意一个项目的 ssh_url_to_repo 识别；取不到就用网页地址的主机名
        sample = await self.request(
            "GET",
            "/projects",
            params={"per_page": 1, "simple": "true", "order_by": "id"},
            forbidden_is_token=False,
        )
        ssh_url = None
        if sample.status_code < 400 and sample.json():
            ssh_url = sample.json()[0].get("ssh_url_to_repo")
        problems: list[str] = []
        warnings: list[str] = []
        is_admin = bool(me.get("is_admin"))
        if not is_admin:
            problems.append("令牌持有人不是管理员：建不了用户、加不了别人的公钥")
        if scopes is None:
            warnings.append("看不出令牌带了哪些权限（GitLab 版本较旧？）：请确认带了 api 和 sudo")
        else:
            if "api" not in scopes:
                problems.append("令牌缺 api 权限")
            if "sudo" not in scopes:
                problems.append("令牌缺 sudo 权限：按某个人的身份查他能管哪些项目要用到")
        return HostInfo(
            kind=self.kind,
            version=f"GitLab {version.get('version') or '?'}",
            holder=str(me.get("username") or ""),
            is_admin=is_admin,
            scopes=scopes,
            ssh_endpoint=_ssh_endpoint(ssh_url, urlsplit(self.base_url).hostname or ""),
            expires_at=expires,
            problems=problems,
            warnings=warnings,
        )

    # ── 账号

    async def users(self, page: int = 1, q: str | None = None) -> HostUserPage:
        rows = await self.page(
            "/users",
            {"search": q or None, "exclude_internal": "true", "without_project_bots": "true"},
            page=page,
        )
        return HostUserPage([_user(u) for u in rows], more=len(rows) >= self.max_per_page)

    async def user(self, user_id: str) -> HostUser | None:
        r = await self.request("GET", f"/users/{quote(user_id, safe='')}")
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise self.rejected(r)
        return _user(r.json())

    async def create_user(self, spec: UserSpec) -> HostUser:
        r = await self.request(
            "POST",
            "/users",
            json={
                "username": spec.username,
                "email": spec.email,
                "name": spec.name,
                "external": spec.external,
                "force_random_password": True,
                "skip_confirmation": True,
            },
        )
        if r.status_code in (400, 409):
            text = error_text(r)
            lowered = text.lower()
            if "username" in lowered and "taken" in lowered:
                raise Conflict(
                    "USERNAME_TAKEN",
                    f"GitLab 上已经有用户名 {spec.username}",
                    username=spec.username,
                )
            if "email" in lowered and "taken" in lowered:
                raise Conflict(
                    "EMAIL_TAKEN",
                    f"GitLab 上已经有用 {spec.email} 的账号：请关联那个已有账号",
                    email=spec.email,
                )
            raise Invalid("INSTANCE_REJECTED", f"GitLab 拒绝建这个用户：{text}")
        if r.status_code >= 400:
            raise self.rejected(r)
        return _user(r.json())

    async def block_user(self, user_id: str) -> None:
        r = await self.request(
            "POST", f"/users/{quote(user_id, safe='')}/block", forbidden_is_token=False
        )
        if r.status_code == 404:
            raise NotFound("REMOTE_USER_NOT_FOUND", "GitLab 上没有这个用户")
        if r.status_code == 403:
            # 管理员令牌被拒停用：多半是 LDAP 停用的、或停用的是管理员本人
            raise Conflict("BLOCK_REJECTED", f"GitLab 不让停用这个用户：{error_text(r)}")
        if r.status_code >= 400:
            raise self.rejected(r)

    # ── 公钥

    async def keys(self, user_id: str) -> list[HostKey]:
        rows = await self.all_pages(f"/users/{quote(user_id, safe='')}/keys")
        return [
            HostKey(
                id=str(k["id"]),
                title=str(k.get("title") or ""),
                key=str(k.get("key") or ""),
                created_at=_datetime(k.get("created_at")),
            )
            for k in rows
        ]

    async def add_key(self, user_id: str, title: str, key: str) -> HostKey:
        r = await self.request(
            "POST", f"/users/{quote(user_id, safe='')}/keys", json={"title": title, "key": key}
        )
        if r.status_code == 400:
            text = error_text(r)
            if "fingerprint" in text.lower() and "taken" in text.lower():
                raise Conflict("KEY_TAKEN", "GitLab 上这把公钥已经挂在别的账号上")
            raise Invalid("INVALID_PUBLIC_KEY", f"GitLab 不接受这把公钥：{text}")
        if r.status_code == 404:
            raise NotFound("REMOTE_USER_NOT_FOUND", "GitLab 上没有这个用户")
        if r.status_code >= 400:
            raise self.rejected(r)
        k = r.json()
        return HostKey(
            id=str(k["id"]),
            title=str(k.get("title") or title),
            key=str(k.get("key") or key),
            created_at=_datetime(k.get("created_at")),
        )

    async def delete_key(self, user_id: str, key_id: str) -> None:
        r = await self.request(
            "DELETE", f"/users/{quote(user_id, safe='')}/keys/{quote(key_id, safe='')}"
        )
        if r.status_code >= 400 and r.status_code != 404:
            raise self.rejected(r)

    async def key_holder(self, fingerprint: str) -> HostUser | None:
        r = await self.request("GET", "/keys", params={"fingerprint": fingerprint})
        if r.status_code >= 400:
            return None
        user = (r.json() or {}).get("user")
        return _user(user) if user else None

    # ── 项目

    async def projects(
        self,
        kind: ProjectKind,
        page: int = 1,
        q: str | None = None,
        manageable_by: str | None = None,
    ) -> HostProjects:
        params: dict[str, Any] = {"search": q or None, "order_by": "path", "sort": "asc"}
        headers: dict[str, str] = {}
        if manageable_by:
            # 按他的身份请 GitLab 筛：他自己是维护者以上的（含继承来的）
            headers["Sudo"] = manageable_by
            params["min_access_level"] = MANAGE_LEVEL
        if kind is ProjectKind.GROUP:
            params["all_available"] = "true"
            rows = await self._page_with("/groups", params, headers, page)
            groups = [
                HostProject(
                    ref=ProjectRef(ProjectKind.GROUP, str(g["id"])),
                    path=str(g.get("full_path") or ""),
                    name=str(g.get("name") or ""),
                    description=str(g.get("description") or ""),
                    web_url=str(g.get("web_url") or ""),
                )
                for g in rows
            ]
            return HostProjects(groups, len(rows) >= PROJECTS_PAGE)
        params["simple"] = "true"
        rows = await self._page_with("/projects", params, headers, page)
        projects = [
            HostProject(
                ref=ProjectRef(ProjectKind.PROJECT, str(p["id"])),
                path=str(p.get("path_with_namespace") or ""),
                name=str(p.get("name") or ""),
                description=str(p.get("description") or ""),
                web_url=str(p.get("web_url") or ""),
            )
            for p in rows
        ]
        return HostProjects(projects, len(rows) >= PROJECTS_PAGE)

    async def _page_with(
        self, path: str, params: dict[str, Any], headers: dict[str, str], page: int
    ) -> list[Any]:
        r = await self.request(
            "GET", path, params={**params, "page": page, "per_page": PROJECTS_PAGE}, headers=headers
        )
        if r.status_code >= 400:
            raise self.rejected(r)
        return list(r.json())

    async def project(self, ref: ProjectRef) -> HostProject:
        body = await self.get_json(self._base(ref))
        if ref.kind is ProjectKind.GROUP:
            path = str(body.get("full_path") or "")
            parent = path.rsplit("/", 1)[0] if "/" in path else ""
            shared = body.get("shared_with_groups") or []
        else:
            path = str(body.get("path_with_namespace") or "")
            ns = body.get("namespace") or {}
            parent = str(ns.get("full_path") or "") if ns.get("kind") == "group" else ""
            shared = body.get("shared_with_groups") or []
        ancestors: list[HostGroup] = []
        if parent:
            parts = parent.split("/")
            ancestors = [
                HostGroup(id="/".join(parts[: i + 1]), path="/".join(parts[: i + 1]))
                for i in range(len(parts))
            ]
        return HostProject(
            ref=ref,
            path=path,
            name=str(body.get("name") or ""),
            description=str(body.get("description") or ""),
            web_url=str(body.get("web_url") or ""),
            ancestors=ancestors,
            shares=[
                HostShare(
                    group_id=str(s.get("group_id")),
                    path=str(s.get("group_full_path") or s.get("group_name") or ""),
                    max_role=role_of(int(s.get("group_access_level") or 0)),
                )
                for s in shared
            ],
        )

    # ── 成员

    async def members(self, ref: ProjectRef, *, effective: bool) -> list[HostMember]:
        suffix = "/members/all" if effective else "/members"
        return [_member(m) for m in await self.all_pages(self._base(ref) + suffix)]

    async def group_members(self, group_id: str, *, effective: bool = False) -> list[HostMember]:
        suffix = "/members/all" if effective else "/members"
        return [
            _member(m) for m in await self.all_pages(f"/groups/{quote(group_id, safe='')}{suffix}")
        ]

    async def member(
        self, ref: ProjectRef, user_id: str, *, effective: bool = True
    ) -> HostMember | None:
        suffix = "/members/all/" if effective else "/members/"
        r = await self.request("GET", self._base(ref) + suffix + quote(user_id, safe=""))
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise self.rejected(r)
        return _member(r.json())

    async def put_member(
        self, ref: ProjectRef, user_id: str, role: str, expires_on: date | None
    ) -> None:
        body = {
            "access_level": level_of(role),
            "expires_at": expires_on.isoformat() if expires_on else None,
        }
        r = await self.request(
            "POST", self._base(ref) + "/members", json={"user_id": int(user_id), **body}
        )
        if r.status_code == 409:
            # 已经是直接成员：改角色和到期
            r = await self.request(
                "PUT", self._base(ref) + f"/members/{quote(user_id, safe='')}", json=body
            )
        if r.status_code >= 400:
            raise self.rejected(r)

    async def remove_member(self, ref: ProjectRef, user_id: str) -> None:
        r = await self.request("DELETE", self._base(ref) + f"/members/{quote(user_id, safe='')}")
        if r.status_code == 404:
            raise Conflict(
                "NOT_DIRECT_MEMBER", "他不是这里的直接成员：继承和共享来的权限要到对应的群组上改"
            )
        if r.status_code >= 400:
            raise self.rejected(r)
