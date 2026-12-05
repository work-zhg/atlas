"""SecretMask：工具输出打码（c4-model/agent/credentials/code-credentials-delivery.html）。

只按本轮下发进沙箱的原文比对，不按「像不像密钥」猜，不误伤正常输出：私钥、文件内容按行比对，机密
环境变量按值比对，出现就换成「[已隐去的凭据]」。令牌、密码不进沙箱，不用遮。

拦得住「不小心打印出来」（只打印了几行、加了行号、被转成 JSON 字符串也行），拦不住有意外传（先编码
再发出去）：最小授权（专用钥匙、只读令牌、外部用户）才是底线。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

__all__ = ["REDACTED", "SecretMask"]

#: 工具输出里凭据原文换成它
REDACTED = "[已隐去的凭据]"
#: 按行比对的最短行长：私钥正文每行 70 个字符，最后一行可能很短；文件里 "}"、"[default]" 这种
#: 短行到处都有，短到会误伤正常输出的不比
_MIN_LINE = 16
#: 按值比对的最短长度：短的变量值（"1"、"true"）到处都有
_MIN_VALUE = 8


@dataclass(frozen=True)
class SecretMask:
    _needles: tuple[str, ...] = ()

    @classmethod
    def build(cls, *, lines: list[str], values: list[str]) -> SecretMask:
        found: set[str] = set()
        for text in lines:
            for line in text.splitlines():
                line = line.strip()
                if len(line) >= _MIN_LINE and not line.startswith("-----"):
                    found.add(line)
        for value in values:
            value = value.strip()
            if len(value) >= _MIN_VALUE:
                found.add(value)
                # 多行的值：每一行也遮（被 grep 出来的只是其中一行）
                found.update(x.strip() for x in value.splitlines() if len(x.strip()) >= _MIN_LINE)
        # 长的先换：一个值包含另一个时，先换掉长的才不会剩下半截
        return cls(tuple(sorted(found, key=len, reverse=True)))

    def empty(self) -> bool:
        return not self._needles

    def redact(self, text: str) -> str:
        if not self._needles or not text:
            return text
        for needle in self._needles:
            if needle in text:
                text = text.replace(needle, REDACTED)
        return text

    def redactor(self) -> Callable[[str], str] | None:
        """交给运行时的打码函数；没有要遮的返回 None（不装）。"""
        return None if self.empty() else self.redact
