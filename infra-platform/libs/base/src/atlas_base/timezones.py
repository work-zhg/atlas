from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .i18n import t

__all__ = ["DEFAULT_TIMEZONE", "known_timezone"]

DEFAULT_TIMEZONE = "Asia/Shanghai"


def known_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError(t("time.unknownTimezone", name=name)) from exc
    return name
