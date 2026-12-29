from __future__ import annotations

import asyncio
import csv
import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Collection
from contextlib import aclosing
from dataclasses import dataclass
from typing import ClassVar

import atlas_doctext as doctext
import httpx
from atlas_redis import SharedSlots
from atlas_servicekit import observed_transport

from ..content import FileKind, StoredFile, extension_of, kind_of
from ..errors import Unavailable
from ..i18n import t
from ..params import Limits
from .model import Preview, PreviewState, View
from .sheets import read_csv, read_sheets

__all__ = [
    "Converter",
    "CsvReader",
    "OfficePdf",
    "Previewer",
    "RawFile",
    "SheetReader",
    "Source",
    "SourceText",
]

logger = logging.getLogger(__name__)

_WAIT_S = 600.0
_REST_S = 10.0
_UNREADABLE = {
    httpx.codes.BAD_REQUEST,
    httpx.codes.UNPROCESSABLE_ENTITY,
    httpx.codes.SERVICE_UNAVAILABLE,
}
BROKEN = t("preview.broken")


@dataclass(frozen=True)
class Source:
    path: str
    size: int
    open: Callable[[], Awaitable[StoredFile]]

    async def read(self) -> bytes:
        found = await self.open()
        return b"".join([chunk async for chunk in found.chunks])

    async def start(self, limit: int) -> tuple[bytes, bool]:
        found = await self.open()
        out = bytearray()
        async with aclosing(found.chunks) as chunks:
            async for chunk in chunks:
                out += chunk
                if len(out) >= limit:
                    break
        data = bytes(out[:limit])
        if self.size <= len(data):
            return data, False
        return data[: data.rfind(b"\n") + 1] or _whole(data), True


class Previewer(ABC):
    kinds: ClassVar[Collection[FileKind]]
    view: ClassVar[View]
    slow: ClassVar[bool] = False
    keep: ClassVar[bool] = True

    def key(self, limits: Limits) -> str:
        return self.view.value

    async def ready(self) -> bool:
        return True

    @abstractmethod
    async def make(self, source: Source, limits: Limits) -> tuple[Preview, bytes | None]: ...


def _whole(data: bytes) -> bytes:
    for cut in range(min(4, len(data))):
        try:
            data[len(data) - 4 - cut : len(data) - cut].decode(errors="strict")
        except UnicodeDecodeError as exc:
            if exc.reason != "unexpected end of data":
                continue
        else:
            return data[: len(data) - cut]
    return data


class SourceText(Previewer):
    kinds = (FileKind.MARKDOWN, FileKind.TEXT)
    view = View.TEXT
    keep = False

    async def make(self, source: Source, limits: Limits) -> tuple[Preview, bytes | None]:
        data, cut = await source.start(limits.source_bytes)
        text = doctext.decode_text(data)
        return Preview(PreviewState.READY, View.TEXT, text=text, truncated=cut), None


class RawFile(Previewer):
    kinds = (FileKind.PDF, FileKind.IMAGE)
    view = View.NONE
    keep = False

    async def make(self, source: Source, limits: Limits) -> tuple[Preview, bytes | None]:
        view = View.PDF if kind_of(source.path) is FileKind.PDF else View.IMAGE
        return Preview(PreviewState.READY, view), None


class CsvReader(Previewer):
    kinds = (FileKind.CSV,)
    view = View.SHEETS
    keep = False

    async def make(self, source: Source, limits: Limits) -> tuple[Preview, bytes | None]:
        data, cut = await source.start(limits.source_bytes)
        try:
            sheet = read_csv(data, limits.sheet_rows, limits.sheet_cols, cut=cut)
        except csv.Error as exc:
            logger.info("读不出这个 CSV：%r", exc)
            return Preview.failed(View.SHEETS, BROKEN), None
        return Preview(PreviewState.READY, View.SHEETS, sheets=[sheet]), None


class SheetReader(Previewer):
    kinds = (FileKind.SHEET,)
    view = View.SHEETS

    def key(self, limits: Limits) -> str:
        return f"{self.view.value}-{limits.sheet_rows}x{limits.sheet_cols}"

    async def make(self, source: Source, limits: Limits) -> tuple[Preview, bytes | None]:
        data = await source.read()
        try:
            sheets = await asyncio.to_thread(
                read_sheets, data, limits.sheet_rows, limits.sheet_cols
            )
        except Exception as exc:
            logger.info("读不出这个 Excel：%r", exc)
            return Preview.failed(View.SHEETS, BROKEN), None
        cut = any(s.truncated for s in sheets)
        return Preview(PreviewState.READY, View.SHEETS, sheets=sheets, truncated=cut), None


class Converter:
    def __init__(
        self,
        base_url: str,
        slots: SharedSlots,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._on = bool(base_url)
        self._slots = slots
        self._down_until = 0.0
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            transport=observed_transport("converter", transport),
            trust_env=False,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def up(self) -> bool:
        return self._on and time.monotonic() >= self._down_until

    async def to_pdf(self, path: str, data: bytes, limits: Limits) -> bytes | None:
        name = f"file.{extension_of(path)}"
        in_turn = limits.convert_seconds * limits.convert_slots
        async with await self._slots.acquire("convert", limit=limits.convert_slots, wait_s=_WAIT_S):
            try:
                r = await self._http.post(
                    "/forms/libreoffice/convert",
                    files={"files": (name, data, "application/octet-stream")},
                    timeout=httpx.Timeout(in_turn, connect=5.0),
                )
            except httpx.ReadTimeout:
                return None
            except httpx.HTTPError as exc:
                raise self._failed(repr(exc)) from exc
        if r.status_code in _UNREADABLE:
            return None
        if r.status_code != httpx.codes.OK:
            raise self._failed(f"HTTP {r.status_code}")
        return r.content

    def _failed(self, why: str) -> Unavailable:
        logger.warning("转换组件没有正常返回：%s", why)
        self._down_until = time.monotonic() + _REST_S
        return Unavailable("PREVIEW_DOWN", t("preview.unavailable"))


class OfficePdf(Previewer):
    kinds = (FileKind.WORD, FileKind.SLIDES, FileKind.OLD_OFFICE)
    view = View.PDF
    slow = True

    def __init__(self, converter: Converter) -> None:
        self._converter = converter

    async def ready(self) -> bool:
        return self._converter.up()

    async def make(self, source: Source, limits: Limits) -> tuple[Preview, bytes | None]:
        pdf = await self._converter.to_pdf(source.path, await source.read(), limits)
        if pdf is None:
            return Preview.failed(View.PDF, BROKEN), None
        return Preview(PreviewState.READY, View.PDF), pdf
