from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class TakeoverNote(BaseModel):
    """交还、不处理时人写的一句说明（交给模型）。"""

    note: str | None = Field(default=None, max_length=500)


class TakeoverLoginOut(BaseModel):
    saved: bool
    sites: list[str] = []


class TakeoverOut(BaseModel):
    approval_id: UUID
    run_id: UUID
    thread_id: UUID
    status: Literal["opened", "approved", "rejected"]
    login: TakeoverLoginOut | None = None


class BrowserLoginOut(BaseModel):
    """「我的登录」里的一行：没有内容，只有站点和时间。"""

    site: str
    captured_at: datetime
    captured_from: UUID | None = None
    expires_at: datetime | None = None
    expired: bool


class BrowserLoginList(BaseModel):
    items: list[BrowserLoginOut]


class BrowserStatusOut(BaseModel):
    """这个会话的浏览器在不在跑：在跑才有画面（看画面不为此新建沙箱）。"""

    running: bool


class BrowserClipboard(BaseModel):
    """浏览器所在虚拟屏幕的剪贴板：人在画面里粘贴（写）、复制（读）。"""

    text: str = Field(max_length=100_000)
