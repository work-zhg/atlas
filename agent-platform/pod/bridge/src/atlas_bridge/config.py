from __future__ import annotations

import json
import shlex
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["BridgeConfig"]

PREFIX = "ATLAS_BRIDGE_"
_OPTIONAL = frozenset({"agent_uid", "agent_gid", "agent_oom_score_adj"})


class BridgeConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    session_id: str = Field(min_length=1)
    token_file: Path = Path("/run/secrets/bridge-token")
    listen_host: str = "0.0.0.0"
    listen_port: int = 8900

    agent_cmd: tuple[str, ...] = Field(min_length=1)
    agent_uid: int | None = None
    agent_gid: int | None = None
    agent_env_allow: tuple[str, ...] = ("PATH", "HOME", "LANG", "LC_ALL", "TERM", "TZ")
    agent_oom_score_adj: int | None = 900
    workspace: Path = Path("/workspace")

    boot_timeout_s: float = 60
    open_timeout_s: float = 120
    acp_request_timeout_s: float = 30
    cancel_grace_s: float = 15
    kill_grace_s: float = 5
    max_message_bytes: int = 32 * 1024 * 1024
    outbox_bytes: int = 64 * 1024 * 1024
    outbox_full_limit_s: float = 30
    max_pending_asks: int = 8
    ledger_size: int = 16

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> BridgeConfig:
        values: dict[str, Any] = {}
        for name in cls.model_fields:
            raw = env.get(PREFIX + name.upper())
            if raw is None:
                continue
            if name == "agent_cmd":
                values[name] = tuple(_argv(raw))
            elif name == "agent_env_allow":
                values[name] = tuple(v.strip() for v in raw.split(",") if v.strip())
            elif raw == "" and name in _OPTIONAL:
                values[name] = None
            else:
                values[name] = raw
        return cls.model_validate(values)

    def read_token(self) -> str:
        token = self.token_file.read_text().strip()
        if not token:
            raise ValueError(f"token 文件为空：{self.token_file}")
        return token

    def agent_env(self, env: Mapping[str, str]) -> dict[str, str]:
        return {k: env[k] for k in self.agent_env_allow if k in env}


def _argv(raw: str) -> list[str]:
    raw = raw.strip()
    if raw.startswith("["):
        value = json.loads(raw)
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError("ATLAS_BRIDGE_AGENT_CMD 必须是字符串数组")
        return value
    return shlex.split(raw)
