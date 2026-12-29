from __future__ import annotations

import asyncio
import io
import os.path
import zipfile
from collections.abc import Iterator
from datetime import datetime
from typing import Any

from ...domain.workspace_layout import FILES_DIR, SPACE_DIR
from ...i18n import t
from .listing import PreviewObject, WorkspaceListing, _paginate
from .objects import head_or_none
from .paths import PathEscape
from .workspace import Workspace, is_hidden

__all__ = ["LIST_MAX_KEYS", "UserFiles"]

LIST_MAX_KEYS = 20_000
USAGE_MAX_KEYS = 200_000
_ALL = 10**9
_DELETE_BATCH = 1000
_ZIP_CHUNK = 64 * 1024


class UserFiles:
    def __init__(self, fs: Workspace) -> None:
        if fs.layout.workspace not in (FILES_DIR, SPACE_DIR):
            raise ValueError("UserFiles 的根必须是 files/ 或应用工作空间")
        self._fs = fs
        self._listing = WorkspaceListing(fs)
        self._s3 = fs._s3
        self._bucket = fs._bucket
        self._root = fs.layout.workspace
        self._prefix = fs.layout.key(f"{self._root}/")

    def rel(self, path: str) -> str:
        p = path.strip().strip("/")
        if not p:
            return ""
        fp = self._fs.gate.resolve_prefix(f"{self._fs.workdir}/{p}/")
        return fp.rel.removeprefix(f"{self._root}/").rstrip("/")

    def _writable(self, path: str) -> str:
        rel = self.rel(path)
        if not rel:
            raise PathEscape(t("file.notRoot"))
        if is_hidden(rel):
            raise PathEscape(t("file.internal", rel=repr(rel)))
        return rel

    def _key(self, rel: str) -> str:
        return self._prefix + rel

    def _objects(self, rel: str, *, limit: int) -> Iterator[dict[str, Any]]:
        base = self._prefix + (f"{rel}/" if rel else "")
        n = 0
        for page in _paginate(self._s3, self._bucket, base):
            for item in page.get("Contents", ()):
                n += 1
                if n > limit:
                    yield {"__truncated__": True}
                    return
                yield item

    def is_file(self, path: str) -> bool:
        rel = self.rel(path)
        if not rel:
            return False
        return head_or_none(self._s3, self._bucket, self._key(rel)) is not None

    def is_dir(self, path: str) -> bool:
        rel = self.rel(path)
        if not rel:
            return True
        page = self._s3.list_objects_v2(Bucket=self._bucket, Prefix=f"{self._key(rel)}/", MaxKeys=1)
        return bool(page.get("KeyCount") or page.get("Contents"))

    def kinds(self, paths: list[str]) -> tuple[list[str], list[str]]:
        levels: dict[str, list[str]] = {}
        for rel in map(self.rel, paths):
            levels.setdefault(rel.rpartition("/")[0], []).append(rel)
        found_files: set[str] = set()
        found_dirs: set[str] = set()
        skip = len(self._root) + 1
        for group in levels.values():
            prefix = f"{self._fs.workdir}/{os.path.commonprefix(group)}"
            # 逐个：对象存储一次只能列一个前缀；选中的多半在同一层，只列一次
            for files, dirs in self._fs.objects.pages(
                self._fs.gate.resolve_prefix(prefix), recursive=False
            ):
                found_files.update(f[skip:] for f in files)
                found_dirs.update(d[skip:].rstrip("/") for d in dirs)
        rels = list(dict.fromkeys(map(self.rel, paths)))
        return [r for r in rels if r in found_files], [r for r in rels if r in found_dirs]

    def files_in(self, dirs: list[str]) -> list[str]:
        wanted = {self.rel(d) for d in dirs}
        if not wanted:
            return []
        common = os.path.commonpath(wanted) if "" not in wanted else ""
        found = []
        for item in self._objects(common, limit=_ALL):
            rel = item["Key"][len(self._prefix) :]
            if not rel.endswith("/") and rel.rpartition("/")[0] in wanted and not is_hidden(rel):
                found.append(rel)
        return found

    def list_dir(self, path: str, *, hidden: bool = False) -> dict[str, Any]:
        rel = self.rel(path)
        base_len = len(self._prefix) + (len(rel) + 1 if rel else 0)
        dirs: dict[str, dict[str, Any]] = {}
        files: list[dict[str, Any]] = []
        truncated = False
        for item in self._objects(rel, limit=LIST_MAX_KEYS):
            if item.get("__truncated__"):
                truncated = True
                break
            rest = item["Key"][base_len:]
            if not rest or (not hidden and is_hidden(rest)):
                continue
            head, sep, tail = rest.partition("/")
            if not sep:
                files.append(_file_out(_join(rel, head), item))
                continue
            d = dirs.setdefault(
                head,
                {
                    "name": head,
                    "path": _join(rel, head),
                    "files": 0,
                    "size": 0,
                    "modified_at": None,
                },
            )
            if tail and not tail.endswith("/"):
                d["files"] += 1
                d["size"] += int(item.get("Size", 0))
                d["modified_at"] = _latest(d["modified_at"], item.get("LastModified"))
        for d in dirs.values():
            d["modified_at"] = d["modified_at"].isoformat() if d["modified_at"] else None
        return {
            "dir": rel,
            "dirs": sorted(dirs.values(), key=lambda d: d["name"]),
            "files": sorted(files, key=lambda f: f["name"]),
            "truncated": truncated,
        }

    def search(self, q: str, *, hidden: bool = False, limit: int = 200) -> dict[str, Any]:
        needle = q.strip().lower()
        found_dirs: dict[str, dict[str, Any]] = {}
        files: list[dict[str, Any]] = []
        truncated = False
        for item in self._objects("", limit=LIST_MAX_KEYS):
            if item.get("__truncated__"):
                truncated = True
                break
            rel = item["Key"][len(self._prefix) :]
            if not rel or (not hidden and is_hidden(rel)):
                continue
            parts = rel.rstrip("/").split("/")
            for i, seg in enumerate(parts[:-1] if not rel.endswith("/") else parts):
                if needle in seg.lower():
                    p = "/".join(parts[: i + 1])
                    found_dirs.setdefault(p, {"name": seg, "path": p})
            if not rel.endswith("/") and needle in parts[-1].lower():
                files.append(_file_out(rel, item))
        if len(files) + len(found_dirs) > limit:
            truncated = True
        dirs = sorted(found_dirs.values(), key=lambda d: d["path"])[:limit]
        files.sort(key=lambda f: f["modified_at"] or "", reverse=True)
        return {"dirs": dirs, "files": files[: max(limit - len(dirs), 0)], "truncated": truncated}

    def usage(self) -> tuple[int, int]:
        size = count = 0
        for item in self._objects("", limit=USAGE_MAX_KEYS):
            if item.get("__truncated__"):
                break
            if item["Key"].endswith("/"):
                continue
            size += int(item.get("Size", 0))
            count += 1
        return size, count

    def open(self, path: str) -> tuple[Any, int]:
        return self._listing.open(self.rel(path))

    def fetch(
        self, path: str, *, byte_range: str | None = None, if_none_match: str | None = None
    ) -> PreviewObject:
        return self._listing.fetch(path, byte_range=byte_range, if_none_match=if_none_match)

    def zip(self, path: str) -> Iterator[bytes]:
        rel = self.rel(path)
        base_len = len(self._prefix) + (len(rel) + 1 if rel else 0)
        keys = [
            item["Key"]
            for item in self._objects(rel, limit=LIST_MAX_KEYS)
            if not item.get("__truncated__")
            and not item["Key"].endswith("/")
            and not is_hidden(item["Key"][base_len:])
        ]
        sink = _Sink()
        with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for key in keys:
                body = self._s3.get_object(Bucket=self._bucket, Key=key)["Body"]
                with zf.open(key[base_len:], "w", force_zip64=True) as dst:
                    for chunk in body.iter_chunks(_ZIP_CHUNK):
                        dst.write(chunk)
                        yield from sink.drain()
                yield from sink.drain()
        yield from sink.drain()

    async def put(self, path: str, data: bytes) -> int:
        rel = self._writable(path)
        if path.endswith("/"):
            raise PathEscape(t("file.nameRequired", path=repr(path)))
        if self.is_dir(rel):
            raise FileExistsError(t("file.folderExists", rel=rel))
        return await self._listing.put(rel, data)

    def mkdir(self, path: str) -> str:
        rel = self._writable(path)
        if self.is_file(rel):
            raise FileExistsError(t("file.fileExists", rel=rel))
        self._s3.put_object(Bucket=self._bucket, Key=f"{self._key(rel)}/", Body=b"")
        return rel

    def move(self, src: str, dst: str) -> str:
        s, d = self._writable(src), self._writable(dst)
        if s == d:
            return d
        if d.startswith(f"{s}/"):
            raise PathEscape(t("file.intoItself"))
        if self.is_file(d) or self.is_dir(d):
            raise FileExistsError(t("file.exists", d=d))
        if self.is_file(s):
            self._copy(self._key(s), self._key(d))
            self._s3.delete_object(Bucket=self._bucket, Key=self._key(s))
            return d
        keys = [item["Key"] for item in self._objects(s, limit=_ALL)]
        if not keys:
            raise FileNotFoundError(s)
        src_base, dst_base = f"{self._key(s)}/", f"{self._key(d)}/"
        for key in keys:
            self._copy(key, dst_base + key[len(src_base) :])
        self._remove(keys)
        return d

    async def delete(self, paths: list[str]) -> None:
        rels = [self._writable(p) for p in paths]
        files, dirs = await asyncio.to_thread(self.kinds, rels)
        if not files and not dirs:
            raise FileNotFoundError(", ".join(rels[:3]))
        root = self._fs.workdir
        result = await self._fs.adelete_many(
            [f"{root}/{f}" for f in files], [f"{root}/{d}/" for d in dirs]
        )
        if result.error:
            raise OSError(result.error)
        await asyncio.to_thread(self._remove_under, dirs)

    def _remove_under(self, dirs: list[str]) -> None:
        # 逐个：对象存储一次只能列一个前缀；删是一批一批删
        self._remove([item["Key"] for d in dirs for item in self._objects(d, limit=_ALL)])

    def clear(self) -> int:
        keys = [item["Key"] for item in self._objects("", limit=_ALL)]
        self._remove(keys)
        return len(keys)

    def _copy(self, src_key: str, dst_key: str) -> None:
        self._s3.copy_object(
            Bucket=self._bucket, Key=dst_key, CopySource={"Bucket": self._bucket, "Key": src_key}
        )

    def _remove(self, keys: list[str]) -> None:
        for i in range(0, len(keys), _DELETE_BATCH):
            batch = keys[i : i + _DELETE_BATCH]
            self._s3.delete_objects(
                Bucket=self._bucket, Delete={"Objects": [{"Key": k} for k in batch]}
            )


class _Sink(io.RawIOBase):
    def __init__(self) -> None:
        self._chunks: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, b: Any) -> int:
        self._chunks.append(bytes(b))
        return len(b)

    def drain(self) -> Iterator[bytes]:
        chunks, self._chunks = self._chunks, []
        yield from chunks


def _join(a: str, b: str) -> str:
    return f"{a}/{b}" if a else b


def _latest(a: datetime | None, b: datetime | None) -> datetime | None:
    if a is None or b is None:
        return a or b
    return max(a, b)


def _file_out(rel: str, item: dict[str, Any]) -> dict[str, Any]:
    modified = item.get("LastModified")
    return {
        "name": rel.rsplit("/", 1)[-1],
        "path": rel,
        "size": int(item.get("Size", 0)),
        "modified_at": modified.isoformat() if modified else None,
        "etag": str(item.get("ETag", "")).strip('"') or None,
    }
