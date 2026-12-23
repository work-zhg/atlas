"""请求上下文：这段代码是在替哪一次请求、哪一次后台活干活。

编号由 API 网关生成（32 位十六进制），经 X-Request-Id 传进来；每一行日志、每一次对内网服务的调用
都带上。
★ 只给日志、排查用，不参与判权：判权只认身份中间件放进来的那一份。
"""

from __future__ import annotations

import contextlib
import contextvars
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

__all__ = [
    "REQUEST_ID_HEADER",
    "RequestContext",
    "background",
    "current_context",
    "entering",
    "new_request_id",
    "outbound_headers",
    "parse_request_id",
]

REQUEST_ID_HEADER = "X-Request-Id"

_FORMAT = re.compile(r"[0-9a-f]{32}")


@dataclass(frozen=True, slots=True)
class RequestContext:
    request_id: str
    #: 后台活：是哪次请求引起的（排队的活、跑很久的智能体）。请求自己为空
    caused_by: str = ""
    #: 后台活的名字（job:…）。请求自己为空
    task: str = ""


_current: contextvars.ContextVar[RequestContext | None] = contextvars.ContextVar(
    "atlas_request_context", default=None
)


def new_request_id() -> str:
    """32 位十六进制。和追踪号（W3C trace-id）同一种格式，两边用同一个编号。"""
    return uuid.uuid4().hex


def parse_request_id(value: str | None) -> str | None:
    """收到的编号格式不对就当没有：外面能塞任意内容进来的话，会撑爆日志、混进别人的记录。"""
    text = (value or "").strip().lower()
    return text if _FORMAT.fullmatch(text) else None


def current_context() -> RequestContext | None:
    return _current.get()


@contextlib.contextmanager
def entering(context: RequestContext) -> Iterator[RequestContext]:
    token = _current.set(context)
    try:
        yield context
    finally:
        _current.reset(token)


def background(
    task: str, *, caused_by: str = ""
) -> contextlib.AbstractContextManager[RequestContext]:
    """一件没有用户在等的活：领一个新编号，记下是谁引起的。

    caused_by 不给，就用现在这次请求的编号（在请求里直接开的后台活）；从队列里取出来的活，
    当时的编号要跟着消息一起存、在这里传回来。
    """
    here = _current.get()
    return entering(
        RequestContext(
            new_request_id(), caused_by=caused_by or (here.request_id if here else ""), task=task
        )
    )


def outbound_headers() -> dict[str, str]:
    """调平台内部的服务时带上的头。★ 不给外部的系统（模型厂商、企业的库）带。"""
    here = _current.get()
    return {REQUEST_ID_HEADER: here.request_id} if here else {}
