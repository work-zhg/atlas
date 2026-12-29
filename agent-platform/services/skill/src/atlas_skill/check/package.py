from __future__ import annotations

import io
import posixpath
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from atlas_base import joined

from ..errors import Invalid
from ..i18n import t

__all__ = ["ArchiveGuard", "Limits", "RawPackage", "ScanBlocked"]

_JUNK_PARTS = ("__MACOSX", ".DS_Store", "__pycache__", ".git")

_BINARY_MAGIC = (
    b"\x7fELF",
    b"MZ",
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
)
_BINARY_EXT = (".so", ".dll", ".dylib", ".exe", ".bin", ".class", ".jar", ".pyc")


@dataclass(frozen=True)
class Limits:
    max_bytes: int
    max_files: int
    max_file_bytes: int


_LAYERS = {
    "archive": t("check.archiveFailed"),
    "structure": t("check.structureFailed"),
}


class ScanBlocked(Invalid):
    default_code = "SCAN_BLOCKED"

    def __init__(self, layer: str, hits: list[str]) -> None:
        super().__init__(_LAYERS[layer].fill(hits=joined(hits[:10])), layer=layer, hits=list(hits))
        self.layer = layer
        self.hits = hits


@dataclass
class RawPackage:
    files: dict[str, bytes] = field(default_factory=dict)
    executable: set[str] = field(default_factory=set)

    @property
    def size(self) -> int:
        return sum(len(b) for b in self.files.values())


class ArchiveGuard:
    @classmethod
    def read_zip(cls, data: bytes, limits: Limits) -> RawPackage:
        hits: list[str] = []
        pkg = RawPackage()
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise ScanBlocked("archive", [t("check.notZip")]) from exc

        infos = [i for i in archive.infolist() if not i.is_dir() and not cls._is_junk(i.filename)]
        if len(infos) > limits.max_files:
            raise ScanBlocked(
                "archive", [t("check.fileCount", count=len(infos), max_files=limits.max_files)]
            )
        declared = sum(i.file_size for i in infos)
        if declared > limits.max_bytes:
            raise ScanBlocked(
                "archive", [t("check.unpackedSize", declared=declared, max_bytes=limits.max_bytes)]
            )

        for info in infos:
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                hits.append(t("check.symlink", filename=info.filename))
                continue
            path = cls._check_path(info.filename, hits)
            if path is None:
                continue
            if info.file_size > limits.max_file_bytes:
                hits.append(t("check.fileSize", path=path, file_size=info.file_size))
                continue
            body = archive.read(info)
            if len(body) > limits.max_file_bytes:
                hits.append(t("check.fileTooLarge", path=path))
                continue
            cls._check_binary(path, body, hits)
            pkg.files[path] = body
            if mode & 0o111:
                pkg.executable.add(path)

        if pkg.size > limits.max_bytes:
            hits.append(t("check.totalSize", size=pkg.size, max_bytes=limits.max_bytes))
        if hits:
            raise ScanBlocked("archive", hits)
        return cls._strip_single_root(pkg)

    @classmethod
    def read_dir(cls, root: Path, limits: Limits) -> RawPackage:
        hits: list[str] = []
        pkg = RawPackage()
        root = root.resolve()
        candidates = sorted(p for p in root.rglob("*") if not p.is_dir() or p.is_symlink())
        for item in candidates:
            rel = item.relative_to(root).as_posix()
            if cls._is_junk(rel):
                continue
            if item.is_symlink():
                hits.append(t("check.symlinkAt", rel=rel))
                continue
            if len(pkg.files) >= limits.max_files:
                raise ScanBlocked("archive", [t("check.tooManyFiles", max_files=limits.max_files)])
            size = item.stat().st_size
            if size > limits.max_file_bytes:
                hits.append(t("check.fileSizeAt", rel=rel, size=size))
                continue
            body = item.read_bytes()
            cls._check_binary(rel, body, hits)
            pkg.files[rel] = body
            if item.stat().st_mode & 0o111:
                pkg.executable.add(rel)
        if pkg.size > limits.max_bytes:
            hits.append(t("check.totalSize", size=pkg.size, max_bytes=limits.max_bytes))
        if hits:
            raise ScanBlocked("archive", hits)
        return pkg

    @staticmethod
    def _is_junk(path: str) -> bool:
        return any(part in _JUNK_PARTS for part in path.split("/"))

    @staticmethod
    def _check_path(raw: str, hits: list[str]) -> str | None:
        if "\x00" in raw or "\\" in raw:
            hits.append(t("check.badPathCharacters", raw=repr(raw)))
            return None
        if raw.startswith("/"):
            hits.append(t("check.absolutePath", raw=raw))
            return None
        norm = posixpath.normpath(raw)
        if norm.startswith("..") or "/../" in f"/{raw}/":
            hits.append(t("check.pathTraversal", raw=raw))
            return None
        return norm

    @staticmethod
    def _check_binary(path: str, data: bytes, hits: list[str]) -> None:
        if path.lower().endswith(_BINARY_EXT) or data.startswith(_BINARY_MAGIC):
            hits.append(t("check.binary", path=path))

    @staticmethod
    def _strip_single_root(pkg: RawPackage) -> RawPackage:
        if "SKILL.md" in pkg.files or not pkg.files:
            return pkg
        roots = {p.split("/", 1)[0] for p in pkg.files}
        if len(roots) != 1 or any("/" not in p for p in pkg.files):
            return pkg
        root = next(iter(roots)) + "/"
        return RawPackage(
            files={p.removeprefix(root): b for p, b in pkg.files.items()},
            executable={p.removeprefix(root) for p in pkg.executable},
        )
