from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from atlas_appconfig import AppConfig, ConfigKey, param_keys

from .settings import WikiSettings

__all__ = ["CONFIG_KEYS", "LimitSource", "Limiter", "Limits"]

MB = 1024 * 1024

FILE_MB = ConfigKey("limit.file_mb", int, default=100, description="单个文件最大多少 MB")
FILES = ConfigKey("limit.files", int, default=5000, description="一个项目最多多少个文件")
SOURCE_KB = ConfigKey(
    "preview.source_kb", int, default=1024, description="文本文件最多显示前多少 KB"
)
SHEET_ROWS = ConfigKey(
    "preview.sheet_rows", int, default=2000, description="Excel 每个工作表最多显示多少行"
)
SHEET_COLS = ConfigKey(
    "preview.sheet_cols", int, default=100, description="Excel 每个工作表最多显示多少列"
)
CONVERT_SECONDS = ConfigKey(
    "preview.convert_seconds", int, default=60, description="一次转换最多多少秒，超过算失败"
)
CONVERT_SLOTS = ConfigKey(
    "preview.convert_slots", int, default=2, description="同时最多转几个文件，全部副本共用"
)
WARM_FILES = ConfigKey(
    "preview.warm_files",
    int,
    default=5,
    description="一次提交里的 Office 文件不超过这么多个，就提前转好；0 = 不提前转",
)
INDEX_CHARS = ConfigKey(
    "search.max_chars", int, default=200_000, description="搜索最多收录一个文件的前多少个字"
)
INDEX_MB = ConfigKey(
    "search.max_file_mb",
    int,
    default=20,
    description="超过这么多 MB 的文件不提取文字，只能按文件名搜",
)

_KEYS = [
    FILE_MB,
    FILES,
    SOURCE_KB,
    SHEET_ROWS,
    SHEET_COLS,
    CONVERT_SECONDS,
    CONVERT_SLOTS,
    WARM_FILES,
    INDEX_CHARS,
    INDEX_MB,
]
CONFIG_KEYS = [*_KEYS, *param_keys(WikiSettings)]


@dataclass(frozen=True)
class Limits:
    file_bytes: int = 100 * MB
    files: int = 5000
    source_bytes: int = MB
    sheet_rows: int = 2000
    sheet_cols: int = 100
    convert_seconds: int = 60
    convert_slots: int = 2
    warm_files: int = 5
    index_chars: int = 200_000
    index_bytes: int = 20 * MB


class Limiter(Protocol):
    async def load(self) -> Limits: ...


class LimitSource:
    def __init__(self, config: AppConfig, *, fixed: Limits | None = None) -> None:
        self._config = config
        self._fixed = fixed

    async def load(self) -> Limits:
        if self._fixed is not None:
            return self._fixed
        values = [max(0, int(v)) for v in await self._config.get_many(*_KEYS)]
        file_mb, files, source_kb, rows, cols, seconds, slots, warm, chars, index_mb = values
        return Limits(
            file_bytes=file_mb * MB,
            files=files,
            source_bytes=source_kb * 1024,
            sheet_rows=rows,
            sheet_cols=cols,
            convert_seconds=max(1, seconds),
            convert_slots=max(1, slots),
            warm_files=warm,
            index_chars=chars,
            index_bytes=index_mb * MB,
        )
