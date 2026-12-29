from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from posixpath import join, normpath
from xml.etree import ElementTree

__all__ = ["Recalc", "Recalculated"]

_CELL = re.compile(r"<c\b(?P<attrs>[^>]*?)(?:/>|>(?P<body>.*?)</c>)", re.S)
_FORMULA = re.compile(r"<f\b[^>]*?(?:/>|>.*?</f>)", re.S)
_VALUE = re.compile(r"<v\b[^>]*?(?:/>|>.*?</v>)", re.S)
_AT = re.compile(r"\br=\"([A-Z]+\d+)\"")
_TYPE = re.compile(r"\s+t=\"[^\"]*\"")
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


@dataclass(frozen=True)
class _Result:
    kind: str
    value: str


class Recalculated(Enum):
    FRESH = "fresh"
    SAME = "same"
    FAILED = "failed"


class Recalc:
    @classmethod
    def run(cls, path: Path) -> Recalculated:
        data = path.read_bytes()
        sheets = _sheets(data)
        if not _has_formulas(data, sheets.values()):
            return Recalculated.SAME
        done = cls._computed(_rewrite(data, dict.fromkeys(sheets.values(), _without_results)))
        if done is None:
            return Recalculated.FAILED
        results = _results(done)
        patch = {
            part: _with_results(results[name]) for name, part in sheets.items() if name in results
        }
        fresh = _rewrite(data, patch)
        if fresh == data:
            return Recalculated.SAME
        path.write_bytes(fresh)
        return Recalculated.FRESH

    @staticmethod
    def _computed(data: bytes) -> bytes | None:
        if shutil.which("soffice") is None:
            return None
        with tempfile.TemporaryDirectory(prefix="wiki-recalc-") as tmp:
            source, out = Path(tmp) / "book.xlsx", Path(tmp) / "out"
            source.write_bytes(data)
            command = ["soffice", f"-env:UserInstallation=file://{tmp}/profile", "--headless"]
            command += ["--convert-to", "xlsx", "--outdir", str(out), str(source)]
            subprocess.run(command, capture_output=True, check=False)
            made = out / "book.xlsx"
            return made.read_bytes() if made.is_file() else None


def _sheets(data: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(data)) as pack:
        links = ElementTree.fromstring(pack.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") or "" for r in links}
        book = ElementTree.fromstring(pack.read("xl/workbook.xml"))
    out = {}
    for sheet in book.iterfind("m:sheets/m:sheet", _NS):
        target = targets.get(sheet.get(_REL)) or ""
        at = target.lstrip("/") if target.startswith("/") else normpath(join("xl", target))
        out[sheet.get("name") or ""] = at
    return out


def _has_formulas(data: bytes, parts: Iterable[str]) -> bool:
    with zipfile.ZipFile(io.BytesIO(data)) as pack:
        return any(_FORMULA.search(pack.read(part).decode()) for part in parts)


def _results(data: bytes) -> dict[str, dict[str, _Result]]:
    out: dict[str, dict[str, _Result]] = {}
    sheets = _sheets(data)
    with zipfile.ZipFile(io.BytesIO(data)) as pack:
        for name, part in sheets.items():
            found = out.setdefault(name, {})
            for cell in _CELL.finditer(pack.read(part).decode()):
                body = cell["body"] or ""
                at, value = _AT.search(cell["attrs"]), _VALUE.search(body)
                if at is None or value is None or _FORMULA.search(body) is None:
                    continue
                kind = _TYPE.search(cell["attrs"])
                found[at[1]] = _Result(kind[0].split('"')[1] if kind else "n", value[0])
    return out


def _rewrite(data: bytes, parts: Mapping[str, Callable[[str], str]]) -> bytes:
    changed = False
    made = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as pack,
        zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as out,
    ):
        for info in pack.infolist():
            raw = pack.read(info)
            if info.filename in parts:
                text = raw.decode()
                new = parts[info.filename](text)
                if new != text:
                    raw, changed = new.encode(), True
            out.writestr(info, raw)
    return made.getvalue() if changed else data


def _without_results(text: str) -> str:
    def cell(m: re.Match[str]) -> str:
        body = m["body"] or ""
        if _FORMULA.search(body) is None:
            return m[0]
        return f"<c{_TYPE.sub('', m['attrs'])}>{_VALUE.sub('', body)}</c>"

    return _CELL.sub(cell, text)


def _with_results(results: Mapping[str, _Result]) -> Callable[[str], str]:
    def cell(m: re.Match[str]) -> str:
        body, at = m["body"] or "", _AT.search(m["attrs"])
        found = results.get(at[1]) if at is not None else None
        if found is None or _FORMULA.search(body) is None or "#NAME?" in found.value:
            return m[0]
        attrs = _TYPE.sub("", m["attrs"])
        kind = "" if found.kind == "n" else f' t="{found.kind}"'
        return f"<c{attrs}{kind}>{_VALUE.sub('', body)}{found.value}</c>"

    return lambda text: _CELL.sub(cell, text)
