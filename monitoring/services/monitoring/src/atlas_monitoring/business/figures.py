from __future__ import annotations

from atlas_base import SOURCE_LOCALE, Text, Versions, localize

from ..rules.text import amount

__all__ = ["figure"]


def figure(value: float, unit: str, digits: int = 0) -> str:
    if not isinstance(unit, Text):
        return amount(value, unit, digits)
    others = getattr(unit, "others", {})
    return Versions(
        amount(value, localize(unit, SOURCE_LOCALE), digits),
        {locale: amount(value, said, digits) for locale, said in others.items()},
    )
