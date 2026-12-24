"""GiteaHost：Gitea API v1，管理员令牌。

    账号     /admin/users（管理员看得到邮箱、是否禁止登录）；
             建用户要给密码：随机生成、要求首次改密；
             数字员工建成受限用户（restricted，和 GitLab 外部用户一样只看得到被授权的仓库）；
             停用 = 禁止登录（prohibit_login）
    公钥     /admin/users/{用户}/keys 给任何用户加；/users/{用户}/keys 列出
    项目     /repos/search；按某人筛用 sudo 参数，再看返回里 permissions.admin
    成员     仓库协作者（直接授权）+ 团队（共享）+ 仓库所有者；没有权限到期

★ Gitea 的接口大多按用户名而不是 id：先按 id 查一次用户名（/users/search?uid=）。
"""

from __future__ import annotations

import secrets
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

__all__ = ["GiteaHost"]

_RANK = {"read": 1, "write": 2, "admin": 3, "owner": 4}


def _user(u: dict[str, Any]) -> HostUser:
    return HostUser(
        id=str(u["id"]),
        username=str(u.get("login") or u.get("username") or ""),
        name=str(u.get("full_name") or ""),
        email=u.get("email") or None,
        blocked=bool(u.get("prohibit_login")) or u.get("active") is False,
        external=bool(u.get("restricted")),
    )


def _datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _role(permission: str | None) -> str | None:
    p = (permission or "").lower()
    return p if p in _RANK else None


class GiteaHost(HttpHost):
    kind = HostKind.GITEA
    size_param = "limit"
    max_per_page = 50

    def __init__(self, http: httpx.AsyncClient, *, base_url: str, token: str, **kw: Any) -> None:
        super().__init__(http, api_url=f"{base_url.rstrip('/')}/api/v1", **kw)
        self.base_url = base_url.rstrip("/")
        self._token = token

    async def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"token {self._token}"}

    async def _login(self, user_id: str) -> str:
        u = await self.user(user_id)
        if u is None:
            raise NotFound("REMOTE_USER_NOT_FOUND", "Gitea 上没有这个用户")
        return u.username

    async def _repo(self, ref: ProjectRef) -> dict[str, Any]:
        if ref.kind is not ProjectKind.PROJECT:
            raise NotFound("NOT_FOUND_ON_INSTANCE", "Gitea 这一期只管仓库，不管组织")
        return dict(await self.get_json(f"/repositories/{quote(ref.id, safe='')}"))

    # ── 连接

    async def info(self) -> HostInfo:
        version = await self.get_json("/version")
        me = await self.get_json("/user")
        is_admin = bool(me.get("is_admin"))
        ssh = None
        r = await self.request("GET", "/repos/search", params={"limit": 1})
        if r.status_code < 400:
            data = (r.json() or {}).get("data") or []
            ssh = data[0].get("ssh_url") if data else None
        host = urlsplit(self.base_url).hostname or ""
        endpoint = f"{host}:22"
        if ssh and "@" in ssh and ":" in ssh and not ssh.startswith("ssh://"):
            endpoint = f"{ssh.split('@', 1)[1].split(':', 1)[0]}:22"
        elif ssh and ssh.startswith("ssh://"):
            parts = urlsplit(ssh)
            endpoint = f"{parts.hostname}:{parts.port or 22}"
        return HostInfo(
            kind=self.kind,
            version=f"Gitea {version.get('version') or '?'}",
            holder=str(me.get("login") or ""),
            is_admin=is_admin,
            ssh_endpoint=endpoint,
            problems=[] if is_admin else ["令牌持有人不是管理员：建不了用户、加不了别人的公钥"],
        )

    # ── 账号

    async def users(self, page: int = 1, q: str | None = None) -> HostUserPage:
        # 管理员的用户列表不能搜；能搜的 /users/search 只认用户名、不认邮箱：取回来再筛
        rows = await self.page("/admin/users", page=page, per_page=self.max_per_page)
        users = [_user(u) for u in rows]
        if q:
            want = q.lower()
            users = [
                u for u in users if want in u.username.lower() or want in (u.email or "").lower()
            ]
        return HostUserPage(users, more=len(rows) >= self.max_per_page)

    async def user(self, user_id: str) -> HostUser | None:
        r = await self.request("GET", "/users/search", params={"uid": user_id, "limit": 1})
        if r.status_code >= 400:
            raise self.rejected(r)
        data = (r.json() or {}).get("data") or []
        return _user(data[0]) if data else None

    async def create_user(self, spec: UserSpec) -> HostUser:
        r = await self.request(
            "POST",
            "/admin/users",
            json={
                "username": spec.username,
                "email": spec.email,
                "full_name": spec.name,
                # Gitea 必须给密码：随机生成、不告诉任何人，人首次登录前用「忘记密码」重设
                "password": secrets.token_urlsafe(24),
                # ★ 数字员工的账号不登录网页：要求改密的账号用令牌走 HTTPS、调接口都被拦（303）
                "must_change_password": not spec.external,
                "send_notify": False,
                "restricted": spec.external,
                "visibility": "private" if spec.external else "public",
            },
        )
        if r.status_code == 422:
            text = error_text(r)
            lowered = text.lower()
            if "user already exists" in lowered or "name is reserved" in lowered:
                raise Conflict(
                    "USERNAME_TAKEN",
                    f"Gitea 上已经有用户名 {spec.username}",
                    username=spec.username,
                )
            if "e-mail" in lowered or "email" in lowered:
                raise Conflict(
                    "EMAIL_TAKEN",
                    f"Gitea 上已经有用 {spec.email} 的账号：请关联那个已有账号",
                    email=spec.email,
                )
            raise Invalid("INSTANCE_REJECTED", f"Gitea 拒绝建这个用户：{text}")
        if r.status_code >= 400:
            raise self.rejected(r)
        return _user(r.json())

    async def block_user(self, user_id: str) -> None:
        login = await self._login(user_id)
        r = await self.request(
            "PATCH",
            f"/admin/users/{quote(login, safe='')}",
            json={"login_name": login, "source_id": 0, "prohibit_login": True},
        )
        if r.status_code >= 400:
            raise self.rejected(r)

    # ── 公钥

    async def keys(self, user_id: str) -> list[HostKey]:
        login = await self._login(user_id)
        rows = await self.all_pages(f"/users/{quote(login, safe='')}/keys")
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
        login = await self._login(user_id)
        r = await self.request(
            "POST",
            f"/admin/users/{quote(login, safe='')}/keys",
            json={"key": key, "title": title, "read_only": False},
        )
        if r.status_code == 422:
            text = error_text(r)
            if "has been used" in text.lower() or "already" in text.lower():
                raise Conflict("KEY_TAKEN", "Gitea 上这把公钥已经挂在别的账号上")
            raise Invalid("INVALID_PUBLIC_KEY", f"Gitea 不接受这把公钥：{text}")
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
        login = await self._login(user_id)
        r = await self.request(
            "DELETE", f"/admin/users/{quote(login, safe='')}/keys/{quote(key_id, safe='')}"
        )
        if r.status_code >= 400 and r.status_code != 404:
            raise self.rejected(r)

    # ── 项目

    async def projects(
        self,
        kind: ProjectKind,
        page: int = 1,
        q: str | None = None,
        manageable_by: str | None = None,
    ) -> HostProjects:
        if kind is ProjectKind.GROUP:
            return HostProjects([], has_more=False)
        params: dict[str, Any] = {
            "q": q or None,
            "sort": "alpha",
            "order": "asc",
            "page": page,
            "limit": PROJECTS_PAGE,
        }
        if manageable_by:
            params["sudo"] = await self._login(manageable_by)
        r = await self.request("GET", "/repos/search", params=params)
        if r.status_code >= 400:
            raise self.rejected(r)
        rows = (r.json() or {}).get("data") or []
        has_more = len(rows) >= PROJECTS_PAGE
        if manageable_by:
            rows = [p for p in rows if (p.get("permissions") or {}).get("admin")]
        return HostProjects([self._project(p) for p in rows], has_more)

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
        full = str(repo.get("full_name") or "")
        owner = repo.get("owner") or {}
        shares: list[HostShare] = []
        ancestors: list[HostGroup] = []
        r = await self.request("GET", f"/repos/{full}/teams")
        if r.status_code < 400:
            for t in r.json() or []:
                role = _role(t.get("permission"))
                if role:
                    shares.append(
                        HostShare(
                            group_id=f"team:{t['id']}",
                            path=f"{owner.get('login')}/{t.get('name')}",
                            max_role="admin" if role == "owner" else role,
                        )
                    )
        if owner.get("login"):
            ancestors.append(HostGroup(id=f"owner:{owner['login']}", path=str(owner["login"])))
        base = self._project(repo)
        return HostProject(
            ref=base.ref,
            path=base.path,
            name=base.name,
            description=base.description,
            web_url=base.web_url,
            ancestors=ancestors,
            shares=shares,
        )

    # ── 成员

    async def _permission(self, full: str, login: str) -> str | None:
        r = await self.request(
            "GET", f"/repos/{full}/collaborators/{quote(login, safe='')}/permission"
        )
        if r.status_code in (403, 404):
            return None
        if r.status_code >= 400:
            raise self.rejected(r)
        return _role((r.json() or {}).get("permission"))

    async def members(self, ref: ProjectRef, *, effective: bool) -> list[HostMember]:
        repo = await self._repo(ref)
        full = str(repo["full_name"])
        out: dict[str, HostMember] = {}
        # 逐个：Gitea 的合作者列表不带权限，只能一个人一个人问
        for u in await self.all_pages(f"/repos/{full}/collaborators"):
            role = await self._permission(full, str(u.get("login"))) or "read"
            out[str(u["id"])] = HostMember(str(u["id"]), str(u.get("login") or ""), role)
        if not effective:
            return list(out.values())
        project = await self.project(ref)
        # 逐个：每个团队各取自己的成员，Gitea 没有一次取几个团队的接口
        for share in project.shares:
            for m in await self.group_members(share.group_id):
                _keep_higher(out, HostMember(m.user_id, m.username, share.max_role))
        # 逐个：每个上级各取自己的成员；Gitea 只有所属组织这一层
        for group in project.ancestors:
            for m in await self.group_members(group.id):
                _keep_higher(out, m)
        return list(out.values())

    async def group_members(self, group_id: str, *, effective: bool = False) -> list[HostMember]:
        kind, _, ident = group_id.partition(":")
        if kind == "team":
            team = await self.get_json(f"/teams/{quote(ident, safe='')}")
            role = _role(team.get("permission")) or "read"
            rows = await self.all_pages(f"/teams/{quote(ident, safe='')}/members")
            return [HostMember(str(u["id"]), str(u.get("login") or ""), role) for u in rows]
        if kind == "owner":
            # 组织的 Owners 团队；个人仓库就是这个人自己
            r = await self.request("GET", f"/orgs/{quote(ident, safe='')}/teams")
            if r.status_code == 404:
                u = await self.get_json(f"/users/{quote(ident, safe='')}")
                return [HostMember(str(u["id"]), str(u.get("login") or ""), "owner")]
            if r.status_code >= 400:
                raise self.rejected(r)
            owners = next((t for t in r.json() or [] if t.get("permission") == "owner"), None)
            if owners is None:
                return []
            rows = await self.all_pages(f"/teams/{owners['id']}/members")
            return [HostMember(str(u["id"]), str(u.get("login") or ""), "owner") for u in rows]
        return []

    async def member(
        self, ref: ProjectRef, user_id: str, *, effective: bool = True
    ) -> HostMember | None:
        repo = await self._repo(ref)
        full = str(repo["full_name"])
        login = await self._login(user_id)
        if not effective:
            r = await self.request("GET", f"/repos/{full}/collaborators/{quote(login, safe='')}")
            if r.status_code == 404:
                return None
            if r.status_code >= 400:
                raise self.rejected(r)
        role = await self._permission(full, login)
        return HostMember(user_id, login, role) if role else None

    async def put_member(
        self, ref: ProjectRef, user_id: str, role: str, expires_on: date | None
    ) -> None:
        if role not in ("read", "write", "admin"):
            raise Invalid("UNKNOWN_ROLE", f"Gitea 不能授这个角色：{role}")
        repo = await self._repo(ref)
        login = await self._login(user_id)
        r = await self.request(
            "PUT",
            f"/repos/{repo['full_name']}/collaborators/{quote(login, safe='')}",
            json={"permission": role},
        )
        if r.status_code >= 400:
            raise self.rejected(r)

    async def remove_member(self, ref: ProjectRef, user_id: str) -> None:
        repo = await self._repo(ref)
        login = await self._login(user_id)
        r = await self.request(
            "DELETE", f"/repos/{repo['full_name']}/collaborators/{quote(login, safe='')}"
        )
        if r.status_code == 404:
            raise Conflict(
                "NOT_DIRECT_MEMBER", "他不是这个仓库的协作者：团队来的权限要到组织的团队上改"
            )
        if r.status_code >= 400:
            raise self.rejected(r)


def _keep_higher(out: dict[str, HostMember], m: HostMember) -> None:
    cur = out.get(m.user_id)
    if cur is None or _RANK.get(m.role, 0) > _RANK.get(cur.role, 0):
        out[m.user_id] = m
