from __future__ import annotations

from atlas_base import DEFAULT_TIMEZONE, SOURCE_LOCALE, current_locale, known_timezone

from ..db.models import User
from ..errors import Invalid
from ..i18n import t
from ..settings import UCSettings

__all__ = ["Languages"]


class Languages:
    def __init__(self, settings: UCSettings) -> None:
        self._opened = settings.open_locales

    def of(self, user: User) -> str:
        return user.locale if user.locale in self._opened else SOURCE_LOCALE

    @staticmethod
    def timezone_of(user: User) -> str:
        return user.timezone or DEFAULT_TIMEZONE

    @staticmethod
    def remember(user: User, timezone: str | None) -> None:
        if user.locale is None:
            user.locale = current_locale()
        if user.timezone is None:
            try:
                user.timezone = known_timezone(timezone or DEFAULT_TIMEZONE)
            except ValueError:
                user.timezone = DEFAULT_TIMEZONE

    def check(self, locale: str) -> str:
        if locale not in self._opened:
            raise Invalid("VALIDATION_FAILED", t("language.notOpen"), field="locale")
        return locale

    @staticmethod
    def check_timezone(name: str) -> str:
        try:
            return known_timezone(name)
        except ValueError as exc:
            raise Invalid("VALIDATION_FAILED", exc.args[0], field="timezone") from exc
