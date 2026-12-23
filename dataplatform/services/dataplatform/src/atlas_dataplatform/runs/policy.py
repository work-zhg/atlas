"""RetryPolicy：失败了还重不重试。"""

from __future__ import annotations

from datetime import timedelta

from .model import FailureKind

__all__ = ["RetryPolicy"]

_DELAYS = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15))
_REPEATABLE = frozenset({FailureKind.TRANSIENT, FailureKind.STALLED})


class RetryPolicy:
    @staticmethod
    def next(kind: FailureKind, retries: int, *, copied: bool) -> timedelta | None:
        """再等多久重试；None = 不重试了，等人处理。

        连不上、超时、卡住，隔 1、5、15 分钟再试。账号不对、少了列、语句报错，重试也一样。
        ★ 检查不过分两种：加工是同一条 SQL 算同一份数据，再算还是不过；从业务库搬过来的（copied）
          可能只是搬的途中写重了一段，换一个新的临时块重搬就好。
        """
        if kind not in _REPEATABLE and not (kind is FailureKind.CHECK and copied):
            return None
        return _DELAYS[retries] if retries < len(_DELAYS) else None
