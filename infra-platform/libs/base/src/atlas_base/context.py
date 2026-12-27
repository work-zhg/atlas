from __future__ import annotations

import contextlib
import contextvars
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

__all__ = [
    "CAUSED_BY_HEADER",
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
CAUSED_BY_HEADER = "X-Caused-By"

_FORMAT = re.compile(r"[0-9a-f]{32}")


@dataclass(frozen=True, slots=True)
class RequestContext:
    request_id: str
    caused_by: str = ""
    task: str = ""


_current: contextvars.ContextVar[RequestContext | None] = contextvars.ContextVar(
    "atlas_request_context", default=None
)


def new_request_id() -> str:
    return uuid.uuid4().hex


def parse_request_id(value: str | None) -> str | None:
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
    here = _current.get()
    return entering(
        RequestContext(
            new_request_id(), caused_by=caused_by or (here.request_id if here else ""), task=task
        )
    )


def outbound_headers() -> dict[str, str]:
    here = _current.get()
    if here is None:
        return {}
    headers = {REQUEST_ID_HEADER: here.request_id}
    if here.caused_by:
        headers[CAUSED_BY_HEADER] = here.caused_by
    return headers
