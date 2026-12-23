"""CodeRepoClient：调代码仓库（coderepo）的内部接口（c4-model/agent/credentials/code-credentials-repo.html）。

    instances()                                        接入的实例和能力
    accounts(subject)                                  主体（人或数字员工）在各实例上的账号
    create_account(subject, instance, username?)       为数字员工建账号（外部用户）
    add_key(subject, instance, public_key, title)      把公钥登记到他在这个实例的账号上
                                                       → 实例上的公钥 id
    delete_key(subject, instance, remote_key_id)       删掉（实例上已经没了也算成功）

★ 集群内、免令牌：请求头 X-Caller-App 写 atlas，X-Uid 写操作人（出站身份，outbound.py）。
  coderepo 自己判能不能替这个主体操作（本人、数字员工的所有者、实例管理员），这里不重复判。
★ 同时实现网站领域的 RepoInstanceSource（instances）：coderepo 接入的实例列为可选网站。
★ coderepo 拒绝时原样带回原因（没有账号、实例不支持代管公钥、你不是它的所有者……）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
from atlas_servicekit import internal_client

from ...errors import AppError, DependencyUnavailable
from ...outbound import outbound_headers
from ..sites.values import RepoInstance

__all__ = [
    "CodeRepoClient",
    "CodeRepoRejected",
    "CodeRepoUnavailable",
    "RemoteKey",
    "RepoAccount",
    "RepoInstance",
]

logger = logging.getLogger(__name__)


class CodeRepoUnavailable(DependencyUnavailable):
    kind = "coderepo_unavailable"


class CodeRepoRejected(AppError):
    """coderepo 拒绝了（4xx）：状态码和原因原样带回。"""

    kind = "coderepo_rejected"

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message, code=code)
        # 422 是请求内容不对，对 Atlas 的调用方来说是 400
        self.status_code = 400 if status == 422 else status
        self.code = code


@dataclass(frozen=True)
class RepoAccount:
    account_uuid: str
    instance_id: str
    instance_name: str
    username: str
    state: str
    created_by_platform: bool
    external: bool | None


@dataclass(frozen=True)
class RemoteKey:
    remote_key_id: str
    title: str
    fingerprint: str | None


def _account(a: dict[str, Any]) -> RepoAccount:
    return RepoAccount(
        account_uuid=str(a["account_uuid"]),
        instance_id=str(a["instance_id"]),
        instance_name=str(a.get("instance_name") or ""),
        username=str(a.get("username") or ""),
        state=str(a.get("state") or ""),
        created_by_platform=bool(a.get("created_by_platform")),
        external=a.get("external"),
    )


class CodeRepoClient:
    #: 测试里换成进程内的假 coderepo（不给 transport 时用它）
    default_transport: httpx.AsyncBaseTransport | None = None

    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._timeout = timeout_s
        self._transport = transport or CodeRepoClient.default_transport

    async def _call(
        self, method: str, path: str, *, json: Any = None, params: dict[str, Any] | None = None
    ) -> Any:
        try:
            async with internal_client(
                "coderepo", timeout=self._timeout, transport=self._transport
            ) as client:
                r = await client.request(
                    method,
                    f"{self.base_url}/internal/v1{path}",
                    json=json,
                    params=params,
                    headers=outbound_headers(),
                )
        except httpx.HTTPError as exc:
            logger.warning("代码仓库不可达：%s %s：%s", method, path, exc)
            raise CodeRepoUnavailable("代码仓库服务暂时连不上，请稍后再试") from exc
        if r.status_code >= 500:
            raise CodeRepoUnavailable(_message(r) or "代码仓库服务暂时不可用，请稍后再试")
        if r.status_code >= 400:
            body = _body(r)
            raise CodeRepoRejected(
                r.status_code,
                str(body.get("code") or f"HTTP_{r.status_code}"),
                _message(r) or f"代码仓库拒绝了（{r.status_code}）",
            )
        if r.status_code == 204 or not r.content:
            return None
        return r.json()

    async def instances(self) -> list[RepoInstance]:
        rows = await self._call("GET", "/instances")
        return [
            RepoInstance(
                instance_id=str(i["instance_id"]),
                name=str(i.get("name") or ""),
                kind=str(i.get("kind") or ""),
                base_url=str(i.get("base_url") or ""),
                ssh_endpoint=i.get("ssh_endpoint"),
                can_create=bool(i.get("can_create")),
                can_manage_keys=bool(i.get("can_manage_keys")),
                healthy=bool(i.get("healthy")),
            )
            for i in rows or []
        ]

    async def accounts(self, subject: UUID) -> list[RepoAccount]:
        return [_account(a) for a in await self._call("GET", f"/subjects/{subject}/accounts") or []]

    async def create_account(
        self, subject: UUID, instance_id: str, username: str | None = None
    ) -> RepoAccount:
        body = await self._call(
            "POST",
            f"/subjects/{subject}/accounts",
            json={"instance_id": instance_id, "username": username or None},
        )
        return _account(body)

    async def add_key(
        self, subject: UUID, instance_id: str, public_key: str, title: str
    ) -> RemoteKey:
        body = await self._call(
            "POST",
            f"/subjects/{subject}/keys",
            json={"instance_id": instance_id, "public_key": public_key, "title": title},
        )
        return RemoteKey(
            remote_key_id=str(body["remote_key_id"]),
            title=str(body.get("title") or title),
            fingerprint=body.get("fingerprint"),
        )

    async def delete_key(self, subject: UUID, instance_id: str, remote_key_id: str) -> None:
        await self._call(
            "DELETE",
            f"/subjects/{subject}/keys/{remote_key_id}",
            params={"instance_id": instance_id},
        )


def _body(r: httpx.Response) -> dict[str, Any]:
    try:
        body = r.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _message(r: httpx.Response) -> str:
    body = _body(r)
    return str(body.get("message") or body.get("detail") or "")[:300]
