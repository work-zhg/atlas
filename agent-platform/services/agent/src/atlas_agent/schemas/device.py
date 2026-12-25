from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, TypedDict
from uuid import UUID

from pydantic import BaseModel, Field, SkipValidation

__all__ = [
    "DeviceChoiceOut",
    "DeviceListOut",
    "DeviceOut",
    "DeviceRenameIn",
    "PairingCodeOut",
    "ThreadDeviceOut",
]


type DeviceState = Literal["online", "offline", "revoked", "unknown"]


class DevicePolicy(TypedDict, total=False):
    """电脑上定的策略（只能在电脑上改）。旧连接器报告的项少一些。"""

    allowed_roots: list[str]
    max_mode: str
    max_sessions: int
    remote_files: bool
    deny: list[str]


class DeviceBrowser(TypedDict, total=False):
    """电脑上的浏览器能力。"""

    installed: bool
    version: str | None
    missing: list[str]
    running: bool
    remote_view: bool


class PairingCodeOut(BaseModel):
    code: str
    expires_at: datetime


class DeviceOut(BaseModel):
    id: UUID
    name: str
    is_default: bool
    status: Literal["online", "offline"]
    os: str | None = None
    connector_version: str | None = None
    paired_at: datetime
    last_seen_at: datetime | None = None
    clis: dict[str, str] = Field(default_factory=dict)
    policy: Annotated[DevicePolicy, SkipValidation] = Field(default_factory=DevicePolicy)
    browser: Annotated[DeviceBrowser, SkipValidation] = Field(default_factory=DeviceBrowser)


class DeviceListOut(BaseModel):
    data: list[DeviceOut]


class DeviceRenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class DeviceChoiceOut(BaseModel):
    """新建本机 CLI 会话时的一台电脑：只有在线、装了这种 CLI 的能选（selectable）。"""

    id: UUID
    name: str
    is_default: bool
    online: bool
    has_cli: bool
    selectable: bool
    allowed_roots: list[str] = Field(default_factory=list)


class ThreadDeviceOut(BaseModel):
    """本机 CLI 会话跑在哪：对话头部显示「设备名 · 本机路径」和在线状态。"""

    id: UUID
    name: str
    project_dir: str
    status: DeviceState = "unknown"
