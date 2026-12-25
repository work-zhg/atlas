from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any, Protocol

from ...domain.workspace_layout import WorkspaceLayout
from .objects import head_or_none
from .paths import FilePath

if TYPE_CHECKING:
    from ...sandbox.base.execution.ports import FileSession

__all__ = ["FileStore", "ObjectStoreFiles", "SandboxFiles"]

_DELETE_BATCH = 1000

Page = tuple[list[str], list[str]]


class FileStore(Protocol):
    def size(self, path: FilePath) -> int | None: ...

    def get(self, path: FilePath) -> bytes: ...

    def put(self, path: FilePath, data: bytes) -> None: ...

    def remove(self, paths: list[FilePath]) -> None: ...

    def pages(self, prefix: FilePath, *, recursive: bool) -> Iterator[Page]: ...


class ObjectStoreFiles:
    def __init__(self, client: Any, bucket: str, layout: WorkspaceLayout) -> None:
        self._s3, self._bucket, self._layout = client, bucket, layout

    def key(self, path: FilePath) -> str:
        return self._layout.key(path.rel)

    def size(self, path: FilePath) -> int | None:
        head = head_or_none(self._s3, self._bucket, self.key(path))
        return None if head is None else int(head.get("ContentLength", 0))

    def get(self, path: FilePath) -> bytes:
        return self._s3.get_object(Bucket=self._bucket, Key=self.key(path))["Body"].read()

    def put(self, path: FilePath, data: bytes) -> None:
        self._s3.put_object(Bucket=self._bucket, Key=self.key(path), Body=data)

    def remove(self, paths: list[FilePath]) -> None:
        keys = [self.key(p) for p in paths]
        if len(keys) == 1:
            self._s3.delete_object(Bucket=self._bucket, Key=keys[0])
            return
        for i in range(0, len(keys), _DELETE_BATCH):
            batch = keys[i : i + _DELETE_BATCH]
            self._s3.delete_objects(
                Bucket=self._bucket, Delete={"Objects": [{"Key": k} for k in batch]}
            )

    def pages(self, prefix: FilePath, *, recursive: bool) -> Iterator[Page]:
        rel_of = self._layout.rel_of_key
        kwargs: dict[str, Any] = {
            "Bucket": self._bucket,
            "Prefix": self.key(prefix),
            "MaxKeys": 1000,
        }
        if not recursive:
            kwargs["Delimiter"] = "/"
        token: str | None = None
        while True:
            if token:
                kwargs["ContinuationToken"] = token
            page = self._s3.list_objects_v2(**kwargs)
            yield (
                [rel_of(item["Key"]) for item in page.get("Contents", ())],
                [rel_of(cp["Prefix"]) for cp in page.get("CommonPrefixes", ())],
            )
            token = page.get("NextContinuationToken")
            if not page.get("IsTruncated") or not token:
                return


class SandboxFiles:
    def __init__(self, files: FileSession, layout: WorkspaceLayout) -> None:
        self._f = files
        self._layout = layout

    def _abs(self, path: FilePath) -> str:
        return self._layout.real(path.rel)

    def size(self, path: FilePath) -> int | None:
        return self._f.size(self._abs(path))

    def get(self, path: FilePath) -> bytes:
        data = self._f.download(self._abs(path))
        if data is None:
            raise FileNotFoundError(path.rel)
        return data

    def put(self, path: FilePath, data: bytes) -> None:
        self._f.upload(self._abs(path), data)

    def remove(self, paths: list[FilePath]) -> None:
        self._f.remove([self._abs(p) for p in paths])

    def pages(self, prefix: FilePath, *, recursive: bool) -> Iterator[Page]:
        directory = prefix.rel.rsplit("/", 1)[0] if "/" in prefix.rel else ""
        rels = sorted(
            rel
            for f in self._f.search(self._layout.real(directory))
            if (rel := self._layout.rel_of_real(f.path)).startswith(prefix.rel)
        )
        if recursive:
            yield rels, []
            return
        direct, groups = [], set()
        for rel in rels:
            rest = rel[len(prefix.rel) :]
            if "/" in rest:
                groups.add(prefix.rel + rest.split("/", 1)[0] + "/")
            else:
                direct.append(rel)
        yield direct, sorted(groups)

    def close(self) -> None:
        self._f.close()
