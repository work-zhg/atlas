from __future__ import annotations

import os
from typing import Any

from atlas_base.languages import SOURCE_LOCALE, match_locale
from atlas_base.phrases import spelled
from atlas_base.texts import words

__all__ = ["computer_locale", "t", "told"]

t = words("atlas_connect")

UNSET = frozenset({"", "C", "POSIX"})
FALLBACK = "en-US"


def computer_locale() -> str:
    chosen = next((v for v in map(os.environ.get, ("LC_ALL", "LC_MESSAGES", "LANG")) if v), "")
    name = chosen.partition(".")[0].partition("@")[0]
    return SOURCE_LOCALE if name in UNSET else match_locale(name.replace("_", "-")) or FALLBACK


def told(message: str) -> dict[str, Any]:
    return {"message": message, "translations": spelled(message=message)}
