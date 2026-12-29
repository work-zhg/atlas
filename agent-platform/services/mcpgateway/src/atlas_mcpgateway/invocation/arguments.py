from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..i18n import t

__all__ = ["ArgumentCheck"]

_JSON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
}


class ArgumentCheck:
    @staticmethod
    def check(schema: Mapping[str, Any], args: Mapping[str, Any]) -> str | None:
        found = schema.get("properties")
        props: Mapping[str, Any] = found if isinstance(found, dict) else {}
        for name in schema.get("required") or []:
            if name not in args or args[name] is None:
                return t("argument.missing", name=name)
        for name, value in args.items():
            prop = props.get(name)
            expected = prop.get("type") if isinstance(prop, dict) else None
            if not isinstance(expected, str) or expected not in _JSON_TYPES or value is None:
                continue
            ok = isinstance(value, _JSON_TYPES[expected])
            if expected in ("integer", "number") and isinstance(value, bool):
                ok = False
            if expected == "integer" and isinstance(value, float) and value.is_integer():
                ok = True
            if not ok:
                return t("argument.wrongType", name=name, expected=expected)
        return None
