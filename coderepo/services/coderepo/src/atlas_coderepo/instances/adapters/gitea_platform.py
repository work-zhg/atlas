from __future__ import annotations

import secrets
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import SecretStr

from ..host import HostUser
from .gitea import _basic, _user
from .gitea_files import GiteaFiles

__all__ = ["PlatformGitea"]

_TAKEN = (409, 422)


class PlatformGitea(GiteaFiles):
    def _ok(self, r: httpx.Response) -> httpx.Response:
        if r.status_code >= 400:
            raise self.rejected(r)
        return r

    async def ensure_org(self, name: str, title: str, mark: str) -> bool:
        r = await self.request("GET", f"/orgs/{quote(name, safe='')}")
        if r.status_code == 404:
            r = await self.request(
                "POST",
                "/orgs",
                json={
                    "username": name,
                    "full_name": title[:100],
                    "description": mark,
                    "visibility": "private",
                    "repo_admin_change_team_access": False,
                },
            )
            if r.status_code in _TAKEN:
                return False
        return self._ok(r).json().get("description") == mark

    async def ensure_team(self, org: str, name: str) -> str:
        path = f"/orgs/{quote(org, safe='')}/teams"
        found = next((t for t in await self.all_pages(path) if t.get("name") == name), None)
        if found is None:
            r = await self.request(
                "POST",
                path,
                json={
                    "name": name,
                    "permission": "read",
                    "units_map": {"repo.code": "read"},
                    "includes_all_repositories": False,
                    "can_create_org_repo": False,
                },
            )
            found = self._ok(r).json()
        return str(found["id"])

    async def join_team(self, team_id: str, login: str) -> None:
        self._ok(
            await self.request(
                "PUT", f"/teams/{quote(team_id, safe='')}/members/{quote(login, safe='')}"
            )
        )

    async def share_with_team(self, team_id: str, path: str, on: bool) -> None:
        r = await self.request(
            "PUT" if on else "DELETE", f"/teams/{quote(team_id, safe='')}/repos/{path}"
        )
        if on or r.status_code != 404:
            self._ok(r)

    async def used_bytes(self, org: str) -> int:
        repos = await self.all_pages(f"/orgs/{quote(org, safe='')}/repos")
        return sum(int(r.get("size") or 0) for r in repos) * 1024

    async def open_user(self, username: str, email: str, name: str) -> HostUser | None:
        r = await self.request(
            "POST",
            "/admin/users",
            json={
                "username": username,
                "email": email,
                "full_name": name[:100],
                "password": secrets.token_urlsafe(24),
                "must_change_password": False,
                "send_notify": False,
                "restricted": True,
                "visibility": "private",
            },
        )
        if r.status_code in _TAKEN:
            return await self._by_email(email)
        return _user(self._ok(r).json())

    async def _by_email(self, email: str) -> HostUser | None:
        r = await self.request("GET", "/admin/emails/search", params={"q": email, "limit": 50})
        rows = self._ok(r).json() or []
        hit = next((e for e in rows if str(e.get("email") or "").lower() == email.lower()), None)
        return await self.user(str(hit["user_id"])) if hit else None

    async def resume_user(self, login: str) -> None:
        await self._edit(login, prohibit_login=False)

    async def issue_token(self, login: str, name: str, scopes: list[str]) -> SecretStr:
        password = secrets.token_urlsafe(24)
        await self._edit(
            login,
            password=password,
            must_change_password=False,
            max_repo_creation=0,
            allow_create_organization=False,
        )
        own = _basic(login, password)
        path = f"/users/{quote(login, safe='')}/tokens"
        r = await self.request("DELETE", f"{path}/{quote(name, safe='')}", auth=own)
        if r.status_code != 404:
            self._ok(r)
        r = await self.request("POST", path, json={"name": name, "scopes": scopes}, auth=own)
        return SecretStr(str(self._ok(r).json()["sha1"]))

    async def _edit(self, login: str, **changes: Any) -> None:
        self._ok(
            await self.request(
                "PATCH",
                f"/admin/users/{quote(login, safe='')}",
                json={"login_name": login, "source_id": 0, **changes},
            )
        )
