from __future__ import annotations

import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath
from xml.etree import ElementTree

__all__ = ["OFFICE", "Broken", "Loss", "OfficeCheck"]

_MAIN = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/workbook.xml",
    ".pptx": "ppt/presentation.xml",
}
OFFICE = frozenset(_MAIN)
_CHART = re.compile(r"/charts/chart(Ex)?\d*\.xml$")
_SLIDE = re.compile(r"^ppt/slides/slide\d+\.xml$")
_UNITS = {"工作表": "个", "页": "页", "图表": "个", "图片": "张", "批注": "条"}


class Broken(Exception):
    pass


@dataclass(frozen=True)
class Loss:
    what: str
    before: int
    after: int

    def __str__(self) -> str:
        unit = _UNITS[self.what]
        return f"{self.what}从 {self.before} {unit}变成 {self.after} {unit}"


class OfficeCheck:
    @classmethod
    def compare(cls, name: str, before: bytes | None, after: bytes) -> list[Loss]:
        now = cls.count(name, after)
        if before is None:
            return []
        try:
            was = cls.count(name, before)
        except Broken:
            return []
        return [Loss(what, was[what], now[what]) for what in _UNITS if now[what] < was[what]]

    @staticmethod
    def count(name: str, data: bytes) -> Counter[str]:
        found: Counter[str] = Counter()
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as pack:
                if _MAIN[PurePosixPath(name).suffix.lower()] not in pack.namelist():
                    raise Broken("缺少正文")
                for part in pack.namelist():
                    if part.endswith((".xml", ".rels")):
                        _tally(part, ElementTree.fromstring(pack.read(part)), found)
        except (zipfile.BadZipFile, ElementTree.ParseError, OSError, RuntimeError) as exc:
            raise Broken(str(exc)) from exc
        return found


def _tally(part: str, root: ElementTree.Element, found: Counter[str]) -> None:
    if _CHART.search(part):
        found["图表"] += 1
    if _SLIDE.match(part):
        found["页"] += 1
    file = PurePosixPath(part).name.lower()
    noted = "comment" in file and "threaded" not in file
    for node in root.iter():
        tag = node.tag.rpartition("}")[2] if isinstance(node.tag, str) else ""
        if tag == "sheet" and part == "xl/workbook.xml":
            found["工作表"] += 1
        elif tag in ("blip", "imagedata"):
            found["图片"] += 1
        elif noted and tag in ("comment", "cm"):
            found["批注"] += 1
