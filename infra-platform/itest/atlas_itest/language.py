from __future__ import annotations

import functools
import os
import re
from collections.abc import Callable
from typing import Any

from playwright.sync_api import FrameLocator, Locator, LocatorAssertions, Page

from .words import SOURCE, Words

LANGUAGE = os.environ.get("ITEST_LANGUAGE", SOURCE)
WORDS = None if LANGUAGE == SOURCE else Words(LANGUAGE)

_FINDS = ("get_by_text", "get_by_label", "get_by_placeholder", "get_by_title")
_NARROWS = {"get_by_role": ("name",), "locator": ("has_text",), "filter": ("has_text",)}
_EXPECTS = {
    "to_have_text": True,
    "not_to_have_text": True,
    "to_contain_text": False,
    "not_to_contain_text": False,
}


def _turned(words: Words, wanted: Any, exact: bool) -> Any:
    if isinstance(wanted, str):
        return words.looked_for(wanted, exact)
    if isinstance(wanted, re.Pattern):
        return words.matched_by(wanted)
    if isinstance(wanted, list | tuple):
        return [_turned(words, one, exact) for one in wanted]
    return wanted


def _finding(words: Words, call: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(call)
    def find(self: Any, text: Any, **more: Any) -> Any:
        return call(self, _turned(words, text, bool(more.get("exact"))), **more)

    return find


def _narrowing(words: Words, call: Callable[..., Any], names: tuple[str, ...]) -> Any:
    @functools.wraps(call)
    def narrow(self: Any, *args: Any, **more: Any) -> Any:
        exact = bool(more.get("exact"))
        turned = {n: _turned(words, more[n], exact) for n in names if n in more}
        return call(self, *args, **{**more, **turned})

    return narrow


def _expecting(words: Words, call: Callable[..., Any], exact: bool) -> Callable[..., Any]:
    @functools.wraps(call)
    def check(self: Any, expected: Any, **more: Any) -> None:
        call(self, _turned(words, expected, exact), **more)

    return check


def look_in(words: Words) -> None:
    for kind in (Page, Locator, FrameLocator):
        for name in _FINDS:
            setattr(kind, name, _finding(words, getattr(kind, name)))
        for name, slots in _NARROWS.items():
            if hasattr(kind, name):
                setattr(kind, name, _narrowing(words, getattr(kind, name), slots))
    for name, exact in _EXPECTS.items():
        call = getattr(LocatorAssertions, name)
        setattr(LocatorAssertions, name, _expecting(words, call, exact))


if WORDS:
    look_in(WORDS)
