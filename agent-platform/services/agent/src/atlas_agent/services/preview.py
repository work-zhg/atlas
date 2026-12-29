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
from ..i18n import t
from ..providers.filesystem import WorkspaceListing, make_workspace
from ..repositories.thread import ThreadRepository
from ..settings import Settings

_KEY = "atlas:preview:{}"


@dataclass(frozen=True)
class PreviewToken:
    thread_id: UUID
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
            return None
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
        found = await threads.get(thread_id)
        if found is None:
            raise NotFound(t("chat.missingId", thread_id=thread_id), thread_id=str(thread_id))
        if not self._settings.workspace_configured:
            raise NotFound(t("workspace.noStorage"))
        return await self._issue(PreviewToken.of_thread(found[0]).to_json())

    async def issue_files(self, owner: UUID) -> tuple[str, datetime]:
        if not self._settings.workspace_configured:
            raise NotFound(t("workspace.noStorage"))
        return await self._issue(PreviewToken.of_files(owner).to_json())

    async def issue_device(self, target: DeviceTarget) -> tuple[str, datetime]:
        return await self._issue({"root": "device", **target.to_json()})

    async def _issue(self, payload: dict[str, str]) -> tuple[str, datetime]:
        token = secrets.token_urlsafe(32)
        ttl = self._settings.preview_token_ttl_s
        await self._redis.set(_KEY.format(token), json.dumps(payload), ex=ttl)
        return token, datetime.now(UTC) + timedelta(seconds=ttl)

    async def resolve(self, token: str) -> WorkspaceListing | DeviceTarget | None:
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
        origin = (self._settings.preview_base_url or request_base).rstrip("/")
        return f"{origin}/v1/previews/{token}/"
