"""ComparePeriod：指标卡和去年同期或上一段时间比（c4-model/report/code-query.html）。

把时间条件往前挪 12 个月（去年同期），或挪一个同样长的区间（上一段时间），再取一次。
指标库的数据只比上一段时间，它一般只留十几天。
没有时间范围就没法比，直接说明，不给一个误导的数。金额、数量显示百分比，比率显示百分点——
怎么显示在前端，这里只给对比期的数。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from ..datasets import DatasetDef, TimeGrain
from .model import Compare, Condition, Scalar

__all__ = ["ComparePeriod"]


def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return date(year, month, 28)


@dataclass(frozen=True)
class ComparePeriod:
    """对比期：把时间条件往前挪一段，其余条件不动。"""

    mode: Compare

    def shifted(
        self, conditions: list[Condition], defn: DatasetDef
    ) -> tuple[list[Condition] | None, str | None]:
        """→ (对比期的条件, 不能比的原因)。"""
        tf = defn.time_field
        idx = next((i for i, c in enumerate(conditions) if c.field == tf and c.op == "range"), None)
        if tf is None or idx is None:
            return None, "没有时间范围，不能比"
        cond = conditions[idx]
        raw_start = cond.values[0] if cond.values else None
        raw_end = cond.values[1] if len(cond.values) > 1 else None
        if not raw_start or not raw_end:
            return None, "时间范围不完整，不能比"
        out = list(conditions)
        if defn.time_grain is TimeGrain.MINUTE:
            if self.mode is Compare.YOY:
                return None, "指标库没有去年的数据，不能和去年同期比"
            lo, hi = datetime.fromisoformat(str(raw_start)), datetime.fromisoformat(str(raw_end))
            shifted: list[Scalar] = [(lo - (hi - lo)).isoformat(), lo.isoformat()]
            out[idx] = cond.model_copy(update={"values": shifted})
            return out, None
        start, end = date.fromisoformat(str(raw_start)[:10]), date.fromisoformat(str(raw_end)[:10])
        if self.mode is Compare.YOY:
            new_start, new_end = _add_months(start, -12), _add_months(end, -12)
        elif defn.time_grain == TimeGrain.MONTH.value and start.day == 1 and end.day == 1:
            months = (end.year - start.year) * 12 + end.month - start.month
            new_start, new_end = _add_months(start, -months), start
        else:
            days = (end - start).days
            new_start, new_end = start - timedelta(days=days), start
        out[idx] = cond.model_copy(update={"values": [new_start.isoformat(), new_end.isoformat()]})
        return out, None
