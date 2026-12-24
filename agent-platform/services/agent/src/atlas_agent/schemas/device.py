"""「我的设备」与新建本机 CLI 会话时选设备、选项目的接口形状（本机 CLI 方案 §2.2 · §2.3）。"""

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


#: 本机 CLI 会话的电脑现在怎样；unknown = 列表接口不查
type DeviceState = Literal["online", "offline", "revoked", "unknown"]


class DevicePolicy(TypedDict, total=False):
    """电脑上定的策略（只能在电脑上改）。旧连接器报告的项少一些。"""

    allowed_roots: list[str]
    #: 权限模式最高到哪一档
    max_mode: str
    max_sessions: int
    #: 让不让在网页上看电脑里的文件
    remote_files: bool
    #: 不许碰的路径
    deny: list[str]


class DeviceBrowser(TypedDict, total=False):
    """电脑上的浏览器能力。"""

    installed: bool
    version: str | None
    #: 没装好时缺哪几样
    missing: list[str]
    running: bool
    remote_view: bool


class PairingCodeOut(BaseModel):
    #: 8 位（中间一个短横线），10 分钟内有效、只能用一次
    code: str
    expires_at: datetime


class DeviceOut(BaseModel):
    id: UUID
    name: str
    is_default: bool
    #: 已吊销的不列
    status: Literal["online", "offline"]
    os: str | None = None
    connector_version: str | None = None
    paired_at: datetime
    last_seen_at: datetime | None = None
    #: 在线时连接器报告的，不在线都是空。装了哪些 CLI（名 → 版本）、本机策略、本机浏览器（旧连接器
    #: 不报告）。★ 不校验：连接器装在用户电脑上，版本有新有旧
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
    #: 本机允许平台使用的目录（项目目录必须在里面）
    allowed_roots: list[str] = Field(default_factory=list)


class ThreadDeviceOut(BaseModel):
    """本机 CLI 会话跑在哪：对话头部显示「设备名 · 本机路径」和在线状态。"""

    id: UUID
    name: str
    project_dir: str
    status: DeviceState = "unknown"
