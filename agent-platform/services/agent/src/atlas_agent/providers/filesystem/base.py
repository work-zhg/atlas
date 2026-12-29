from __future__ import annotations

import fnmatch
import posixpath

from atlas_engine.contracts import (
    EDIT_MAX_BYTES,
    SEARCH_MAX_KEYS,
    DeleteResult,
    EditResult,
    FilesystemProtocol,
    ReadResult,
    SearchResult,
    WriteResult,
    create_file_data,
    slice_read_response,
)

from ...i18n import t

__all__ = ["FilesystemProtocol", "MemoryFilesystem"]


class MemoryFilesystem:
    def __init__(self) -> None:
        self._files: dict[str, str] = {}

    def _norm(self, path: str) -> str:
        norm = posixpath.normpath(posixpath.join("/", path))
        if norm in ("/", "."):
            msg = t("file.insideOnly", path=repr(path))
            raise ValueError(msg)
        return norm.lstrip("/")

    def read(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        key = self._norm(path)
        if key not in self._files:
            return ReadResult(error=f"File '{path}' not found")
        return slice_read_response(create_file_data(self._files[key]), offset, limit)

    async def aread(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        return self.read(path, offset, limit)

    def search(
        self, prefix: str, *, pattern: str | None = None, max_keys: int = SEARCH_MAX_KEYS
    ) -> SearchResult:
        base = prefix.strip("/")
        base = f"{base}/" if base else ""
        recursive = bool(pattern and "**" in pattern)
        keys: list[str] = []
        prefixes: set[str] = set()
        truncated = False
        for key in sorted(self._files):
            if not key.startswith(base):
                continue
            rel = key[len(base) :]
            if not rel:
                continue
            if not recursive and "/" in rel:
                prefixes.add(f"{base}{rel.split('/', 1)[0]}/")
                continue
            if pattern:
                stem = pattern[3:] if pattern.startswith("**/") else pattern
                if not (
                    fnmatch.fnmatch(posixpath.basename(key), stem) or fnmatch.fnmatch(key, pattern)
                ):
                    continue
            if len(keys) >= max_keys:
                truncated = True
                break
            keys.append(key)
        return SearchResult(keys=keys, common_prefixes=sorted(prefixes), truncated=truncated)

    async def asearch(
        self, prefix: str, *, pattern: str | None = None, max_keys: int = SEARCH_MAX_KEYS
    ) -> SearchResult:
        return self.search(prefix, pattern=pattern, max_keys=max_keys)

    def write(self, path: str, content: str) -> WriteResult:
        self._files[self._norm(path)] = content
        return WriteResult(path=path)

    async def awrite(self, path: str, content: str) -> WriteResult:
        return self.write(path, content)

    def edit(
        self, path: str, old_string: str, new_string: str, *, replace_all: bool = False
    ) -> EditResult:
        key = self._norm(path)
        if key not in self._files:
            return EditResult(error=f"File '{path}' not found")
        content = self._files[key]
        if len(content.encode("utf-8")) > EDIT_MAX_BYTES:
            return EditResult(error=f"File '{path}' is over the edit limit; use execute with sed.")
        count = content.count(old_string)
        if count == 0:
            return EditResult(error=f"String not found in '{path}': {old_string!r}")
        if count > 1 and not replace_all:
            return EditResult(
                error=f"String appears {count} times in '{path}'. Pass replace_all=true."
            )
        updated = content.replace(old_string, new_string, -1 if replace_all else 1)
        self._files[key] = updated
        return EditResult(
            path=path,
            occurrences=count if replace_all else 1,
            size_bytes=len(updated.encode("utf-8")),
        )

    async def aedit(
        self, path: str, old_string: str, new_string: str, *, replace_all: bool = False
    ) -> EditResult:
        return self.edit(path, old_string, new_string, replace_all=replace_all)

    def delete(self, path: str, *, recursive: bool = False) -> DeleteResult:
        if not recursive:
            key = self._norm(path)
            if key not in self._files:
                return DeleteResult(error=f"File '{path}' not found")
            del self._files[key]
            return DeleteResult(path=path)
        base = self._norm(path).rstrip("/") + "/"
        victims = [k for k in self._files if k.startswith(base)]
        if not victims:
            return DeleteResult(error=f"Nothing to delete under '{path}'")
        for k in victims:
            del self._files[k]
        return DeleteResult(path=path)

    async def adelete(self, path: str, *, recursive: bool = False) -> DeleteResult:
        return self.delete(path, recursive=recursive)
