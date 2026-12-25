from __future__ import annotations

import csv
import io

from .docir import Block, DocIR
from .extractor.builtin import decode_text

__all__ = ["TabularParser"]


def _clean_rows(rows: list[list[object]]) -> list[list[str]]:
    out = []
    for r in rows:
        cells = ["" if c is None else str(c).strip() for c in r]
        if any(cells):
            out.append(cells)
    return out


class TabularParser:
    @staticmethod
    def xlsx(data: bytes, filename: str = "") -> DocIR:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        blocks: list[Block] = []
        try:
            multi = len(wb.worksheets) > 1
            for ws in wb.worksheets:
                rows = _clean_rows([list(r) for r in ws.iter_rows(values_only=True)])
                if len(rows) < 2:
                    continue
                if multi:
                    blocks.append(Block(type="heading", text=ws.title, level=1))
                blocks.append(
                    Block(
                        type="table",
                        text=ws.title,
                        table={"rows": rows, "header_rows": 1},
                        attrs={"sheet": ws.title},
                    )
                )
        finally:
            wb.close()
        return DocIR(blocks=blocks, meta={"parser": "xlsx"}, report={"tables": len(blocks)})

    @staticmethod
    def csv(data: bytes, filename: str = "") -> DocIR:
        rows = _clean_rows([list(r) for r in csv.reader(io.StringIO(decode_text(data)))])
        if len(rows) < 2:
            return DocIR(meta={"parser": "csv"})
        return DocIR(
            blocks=[Block(type="table", table={"rows": rows, "header_rows": 1})],
            meta={"parser": "csv"},
            report={"tables": 1},
        )
