"""会话文件预览：令牌签发与解析（doc/detail/file-preview.html §06）。

★ 预览站点按 URL 路径取文件，iframe / img / 新标签都带不了 X-User-Id ——
  所以凭据是 URL 路径里的一个短期令牌。放在路径而不是 query：相对路径
  解析（`<script src="app.js">`）会丢掉 query。

★ 令牌存 Redis 而不是做成签名串：可吊销、不用管密钥轮换。代价是每个子资源
  一次 Redis GET，原型规模（几十个文件）无压力。

★ 解析**不碰数据库**：签发时把构造工作区要的（人、会话、工作目录）一并存进去。站点的每个
  子资源都会走一次解析，不该各占一条 DB 连接。
★ 三种根：会话的工作目录（对话里的预览）、这个人的全部文件 files/（工作空间页面），
  或本机 CLI 会话在电脑上的项目目录（经设备网关现读，本机 CLI 方案 §5）。
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_redis import RedisClient

from ..db.models import Thread
from ..device.files import DeviceTarget
from ..errors import NotFound
from ..providers.filesystem import WorkspaceListing, make_workspace
from ..repositories.thread import ThreadRepository
from ..settings import Settings

_KEY = "atlas:preview:{}"


@dataclass(frozen=True)
class PreviewToken:
    """一张预览令牌能打开哪个工作区。令牌本身是随机串，这里是它在 Redis 里对应的内容。"""

    thread_id: UUID
    #: 工作区的 key 里有主体段，取的是会话的文件主体而不是当前请求者
    owner_id: UUID
    workspace_dir: str
    space: str | None = None

    @classmethod
    def of_thread(cls, thread: Thread) -> PreviewToken:
        return cls(
            thread.thread_uuid, thread.owner_uuid, thread.workspace_dir, thread.space_prefix or None
        )

    @classmethod
    def of_files(cls, owner: UUID) -> PreviewToken:
        # 整个文件区不属于哪个会话：thread_id 只决定 .atlas/{会话}/，用不到，放人的 id 占位
        return cls(owner, owner, "")

    def to_json(self) -> dict[str, str]:
        return {
            "thread_id": str(self.thread_id),
            "owner_id": str(self.owner_id),
            "workspace_dir": self.workspace_dir,
            **({"space": self.space} if self.space else {}),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> PreviewToken | None:
        if "workspace_dir" not in data:
            return None  # 0044 之前签发的（按旧布局），当作失效：前端会重新签发
        return cls(
            UUID(data["thread_id"]),
            UUID(data["owner_id"]),
            data["workspace_dir"],
            data.get("space"),
        )

    def open(self, settings: Settings) -> WorkspaceListing | None:
        fs = make_workspace(
            settings, self.owner_id, self.thread_id, self.workspace_dir, space=self.space
        )
        return None if fs is None else WorkspaceListing(fs)


class PreviewTokens:
    def __init__(self, redis: RedisClient, settings: Settings) -> None:
        self._redis = redis
        self._settings = settings

    async def issue(self, threads: ThreadRepository, thread_id: UUID) -> tuple[str, datetime]:
        """为一个会话签发预览令牌 → (token, 过期时间)。

        ★ 读权限现在等价于「会话存在」（决策 1：不做鉴权），与 list_files /
          download 一致。有鉴权之后在这里加 created_by == user 的检查。
        """
        found = await threads.get(thread_id)
        if found is None:
            raise NotFound(f"会话 {thread_id} 不存在", thread_id=str(thread_id))
        if not self._settings.workspace_configured:
            raise NotFound("没有配置对象存储，这个部署没有文件能力")
        return await self._issue(PreviewToken.of_thread(found[0]).to_json())

    async def issue_files(self, owner: UUID) -> tuple[str, datetime]:
        """为一个人的全部文件（files/，工作空间页面）签发预览令牌。只给本人签发（调用方保证）。"""
        if not self._settings.workspace_configured:
            raise NotFound("没有配置对象存储，这个部署没有文件能力")
        return await self._issue(PreviewToken.of_files(owner).to_json())

    async def issue_device(self, target: DeviceTarget) -> tuple[str, datetime]:
        """本机 CLI 会话：电脑上的项目目录。调用方已核对归属（DeviceFiles.target）。"""
        return await self._issue({"root": "device", **target.to_json()})

    async def _issue(self, payload: dict[str, str]) -> tuple[str, datetime]:
        token = secrets.token_urlsafe(32)
        ttl = self._settings.preview_token_ttl_s
        await self._redis.set(_KEY.format(token), json.dumps(payload), ex=ttl)
        return token, datetime.now(UTC) + timedelta(seconds=ttl)

    async def resolve(self, token: str) -> WorkspaceListing | DeviceTarget | None:
        """令牌 → 工作区（或电脑上的项目目录）。失效返回 None。每次命中续期（滑动过期）。"""
        key = _KEY.format(token)
        raw = await self._redis.get(key)
        if raw is None:
            return None
        await self._redis.expire(key, self._settings.preview_token_ttl_s)
        data: dict[str, Any] = json.loads(raw)
        if data.get("root") == "device":
            return DeviceTarget.from_json(data)
        token_of = PreviewToken.from_json(data)
        return None if token_of is None else token_of.open(self._settings)

    def base_url(self, token: str, *, request_base: str) -> str:
        """站点根地址（以 / 结尾，相对路径据此解析）。"""
        origin = (self._settings.preview_base_url or request_base).rstrip("/")
        return f"{origin}/v1/previews/{token}/"
