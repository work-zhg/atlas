from __future__ import annotations

import secrets

from atlas_base import Text

from ..errors import Invalid
from ..i18n import t
from ..settings import UCSettings

__all__ = ["PasswordPolicy"]

_UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
_LOWER = "abcdefghijkmnpqrstuvwxyz"
_DIGIT = "23456789"
_SYMBOL = "!@#$%^&*"


class PasswordPolicy:
    def __init__(self, settings: UCSettings) -> None:
        self.settings = settings

    def violations(self, raw: str) -> list[Text]:
        errs: list[Text] = []
        if len(raw) < self.settings.password_min_len:
            errs.append(t("password.ruleMinLength", min_len=self.settings.password_min_len))
        if len(raw) > 128:
            errs.append(t("password.ruleMaxLength"))
        if self.settings.password_need_upper and not any(c.isupper() for c in raw):
            errs.append(t("password.ruleUpper"))
        if self.settings.password_need_digit and not any(c.isdigit() for c in raw):
            errs.append(t("password.ruleDigit"))
        if self.settings.password_need_symbol and all(c.isalnum() for c in raw):
            errs.append(t("password.ruleSymbol"))
        return errs

    def require(self, raw: str) -> None:
        errs = self.violations(raw)
        if errs:
            raise Invalid("PASSWORD_POLICY", t("password.notMet", errs=list(errs)), unmet=errs)

    def text(self) -> Text:
        parts = [t("password.ruleMinLength", min_len=self.settings.password_min_len)]
        if self.settings.password_need_upper:
            parts.append(t("password.ruleUpper"))
        if self.settings.password_need_digit:
            parts.append(t("password.ruleDigit"))
        if self.settings.password_need_symbol:
            parts.append(t("password.ruleSymbol"))
        return t("password.rules", rules=parts)

    def temp_password(self) -> str:
        length = max(12, self.settings.password_min_len)
        chars = [secrets.choice(_UPPER), secrets.choice(_DIGIT), secrets.choice(_SYMBOL)]
        pool = _UPPER + _LOWER + _DIGIT
        chars += [secrets.choice(pool) for _ in range(length - len(chars))]
        secrets.SystemRandom().shuffle(chars)
        return "".join(chars)
