from __future__ import annotations

import os
import sys
from importlib.util import source_from_cache
from pathlib import Path
from typing import Any

_opened: set[str] = set()


def _note(event: str, args: tuple[Any, ...]) -> None:
    if event == "open" and isinstance(args[0], str):
        _opened.add(os.path.abspath(args[0]))


def _source(name: str) -> str:
    try:
        return source_from_cache(name)
    except ValueError:
        return name


def pytest_sessionfinish() -> None:
    names = sorted({_source(name) for name in _opened})
    Path(os.environ["OPENED_FILES"]).write_text("\n".join(names), encoding="utf-8")


sys.addaudithook(_note)
