from __future__ import annotations

import io
import zipfile
from functools import cache
from pathlib import Path

__all__ = ["SAMPLE_NAME", "sample_package"]

SAMPLE_NAME = "meeting-notes.zip"
_FILES = Path(__file__).parent / "files"
_DEFAULT = "zh-CN"


@cache
def sample_package(locale: str) -> bytes:
    root = _FILES / locale
    if not root.is_dir():
        root = _FILES / _DEFAULT
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as package:
        for file in sorted(root.rglob("*.md")):
            package.write(file, file.relative_to(root).as_posix())
    return out.getvalue()
