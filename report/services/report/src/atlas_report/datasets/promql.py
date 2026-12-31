from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from ..connections import Series
from ..i18n import t
from .expr import ExprError

__all__ = ["METRIC_TAG", "TIME_FIELD", "PromExpr", "Rollup", "labels_of", "together"]

TIME_FIELD = "__time__"
METRIC_TAG = "__metric__"

_LABEL = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")


class Rollup(StrEnum):
    """几条线、几个采样怎么合成一个数。"""

    MAX = "max"
    AVG = "avg"
    SUM = "sum"

    @property
    def over_time(self) -> str:
        return "avg" if self is Rollup.AVG else "max"


@dataclass(frozen=True)
class PromExpr:
    promql: str
    rollup: Rollup
    cols: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @classmethod
    def parse(cls, text: str | None, rollup: Rollup) -> PromExpr:
        if not text or not text.strip():
            raise ExprError(t("promql.empty"), 0)
        return cls(text.strip(), rollup)

    def text(self) -> str:
        return self.promql

    def display(self, labels: dict[str, str]) -> str:
        return self.promql


def together(parts: Iterable[str]) -> str:
    return "\nor\n".join(
        f'label_replace({part}, "{METRIC_TAG}", "{i}", "", "")' for i, part in enumerate(parts)
    )


def labels_of(series: Iterable[Series]) -> list[str]:
    found = {name for s in series for name in s.labels}
    return sorted(n for n in found if _LABEL.fullmatch(n) and not n.startswith("__"))
