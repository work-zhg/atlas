from __future__ import annotations

import io
from datetime import date, datetime, time
from typing import Any

from .model import Sheet

__all__ = ["read_sheets"]


def _shown(value: Any, formula: Any) -> str:
    if value is None:
        return "" if formula is None else str(formula)
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        midnight = value.time() == time()
        return value.date().isoformat() if midnight else value.isoformat(" ", "seconds")
    if isinstance(value, date | time):
        return value.isoformat()
    if isinstance(value, float):
        return f"{value:.15g}"
    return str(value)


def _trimmed(rows: list[list[str]]) -> list[list[str]]:
    while rows and not any(rows[-1]):
        rows.pop()
    width = max((i + 1 for row in rows for i, cell in enumerate(row) if cell), default=0)
    return [row[:width] + [""] * (width - len(row)) for row in rows]


def read_sheets(data: bytes, max_rows: int, max_cols: int) -> list[Sheet]:
    import openpyxl

    values = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    formulas = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    try:
        out = []
        for ws, fx in zip(values.worksheets, formulas.worksheets, strict=True):
            area = {"max_row": max_rows + 1, "max_col": max_cols + 1, "values_only": True}
            rows = [
                [_shown(v, f) for v, f in zip(line, raw, strict=False)]
                for line, raw in zip(ws.iter_rows(**area), fx.iter_rows(**area), strict=False)
            ]
            rows = _trimmed(rows)
            truncated = len(rows) > max_rows or any(len(r) > max_cols for r in rows)
            out.append(Sheet(ws.title, [r[:max_cols] for r in rows[:max_rows]], truncated))
        return out
    finally:
        values.close()
        formulas.close()
