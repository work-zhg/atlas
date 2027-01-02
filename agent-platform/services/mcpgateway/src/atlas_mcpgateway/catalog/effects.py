from __future__ import annotations

import re

from ..upstream.kinds import Effect

__all__ = ["EffectPolicy"]

_DELETES = (
    "delete",
    "remove",
    "destroy",
    "drop",
    "purge",
    "erase",
    "wipe",
    "truncate",
    "clear",
    "uninstall",
)
_DELETES_ZH = ("删除", "清空", "清除", "移除")
_WEIGHT: dict[Effect, int] = {"read": 0, "write": 1, "destructive": 2}
_FIRST_WORD = re.compile(r"^(?:[A-Z]+(?![a-z])|[A-Za-z][a-z]*)")


class EffectPolicy:
    @classmethod
    def judge(cls, declared: Effect, name: str) -> Effect:
        return max(declared, cls._by_name(name), key=_WEIGHT.__getitem__)

    @staticmethod
    def default_on(effect: Effect) -> bool:
        return effect != "destructive"

    @staticmethod
    def _by_name(name: str) -> Effect:
        word = _FIRST_WORD.match(name)
        deletes = word is not None and word.group(0).lower() in _DELETES
        return "destructive" if deletes or name.startswith(_DELETES_ZH) else "read"
