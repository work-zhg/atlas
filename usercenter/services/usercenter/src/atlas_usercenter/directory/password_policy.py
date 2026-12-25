from __future__ import annotations

import secrets

from ..errors import Invalid
from ..settings import UCSettings

__all__ = ["PasswordPolicy"]

_UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
_LOWER = "abcdefghijkmnpqrstuvwxyz"
_DIGIT = "23456789"
_SYMBOL = "!@#$%^&*"


class PasswordPolicy:
    def __init__(self, settings: UCSettings) -> None:
        self.settings = settings

    def violations(self, raw: str) -> list[str]:
        errs: list[str] = []
        if len(raw) < self.settings.password_min_len:
            errs.append(f"至少 {self.settings.password_min_len} 位")
        if len(raw) > 128:
            errs.append("最多 128 位")
        if self.settings.password_need_upper and not any(c.isupper() for c in raw):
            errs.append("含大写字母")
        if self.settings.password_need_digit and not any(c.isdigit() for c in raw):
            errs.append("含数字")
        if self.settings.password_need_symbol and all(c.isalnum() for c in raw):
            errs.append("含特殊字符")
        return errs

    def require(self, raw: str) -> None:
        errs = self.violations(raw)
        if errs:
            raise Invalid("PASSWORD_POLICY", f"密码不符合要求：{'、'.join(errs)}", unmet=errs)

    def text(self) -> str:
        parts = [f"至少 {self.settings.password_min_len} 位"]
        if self.settings.password_need_upper:
            parts.append("含大写字母")
        if self.settings.password_need_digit:
            parts.append("含数字")
        if self.settings.password_need_symbol:
            parts.append("含特殊字符")
        return "、".join(parts)

    def temp_password(self) -> str:
        length = max(12, self.settings.password_min_len)
        chars = [secrets.choice(_UPPER), secrets.choice(_DIGIT), secrets.choice(_SYMBOL)]
        pool = _UPPER + _LOWER + _DIGIT
        chars += [secrets.choice(pool) for _ in range(length - len(chars))]
        secrets.SystemRandom().shuffle(chars)
        return "".join(chars)
