"""游标分页：一直在长、按时间倒序的列表用它（会话、消息、通知）。

不用页码：翻得深时慢，翻页中间有新的插进来，还会重复或漏掉。游标是这一页最后一条的
（时间，uuid），下一页从它后面接着取；uuid 用来分开同一时刻的几条。
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from uuid import UUID

__all__ = ["InvalidCursor", "decode_cursor", "encode_cursor"]


class InvalidCursor(ValueError):
    """不是 encode_cursor 给出去的那种。"""


def encode_cursor(ts: datetime, id_: UUID) -> str:
    raw = f"{ts.isoformat()}|{id_}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    padding = "=" * (-len(cursor) % 4)
    try:
        raw = base64.urlsafe_b64decode(cursor + padding).decode()
        ts_str, id_str = raw.split("|", 1)
        return datetime.fromisoformat(ts_str), UUID(id_str)
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidCursor(f"游标格式不合法: {cursor!r}") from exc
