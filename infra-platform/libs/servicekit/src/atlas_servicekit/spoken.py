from __future__ import annotations

import inspect
from collections.abc import Callable, Iterable
from functools import wraps
from typing import Any

from atlas_base import localize_all
from fastapi import Response
from fastapi.routing import APIRoute
from starlette.routing import BaseRoute

__all__ = ["speak_the_language_of_the_request"]

_SPOKEN = "__atlas_spoken__"


def speak_the_language_of_the_request(routes: Iterable[BaseRoute]) -> None:
    for route in routes:
        if isinstance(route, APIRoute):
            _speak(route)
        elif included := getattr(route, "original_router", None):
            speak_the_language_of_the_request(included.routes)


def _speak(route: APIRoute) -> None:
    call = route.endpoint
    body = inspect.unwrap(call)
    streams = inspect.isgeneratorfunction(body) or inspect.isasyncgenfunction(body)
    if streams or hasattr(call, _SPOKEN):
        return
    spoken = _awaited(call) if inspect.iscoroutinefunction(body) else _called(call)
    setattr(spoken, _SPOKEN, True)
    route.endpoint = route.dependant.call = spoken


def _awaited(call: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(call)
    async def spoken(*args: Any, **kwargs: Any) -> Any:
        return _said(await call(*args, **kwargs))

    return spoken


def _called(call: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(call)
    def spoken(*args: Any, **kwargs: Any) -> Any:
        return _said(call(*args, **kwargs))

    return spoken


def _said(answer: Any) -> Any:
    return answer if isinstance(answer, Response) else localize_all(answer)
