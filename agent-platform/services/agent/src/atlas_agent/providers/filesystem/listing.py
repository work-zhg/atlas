from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from botocore.exceptions import ClientError

from ...domain.workspace_layout import Area
from ...i18n import t
from .objects import is_missing
from .paths import PathEscape
from .workspace import Workspace, is_hidden

__all__ = ["PreviewObject", "WorkspaceListing"]


class WorkspaceListing:
    def __init__(self, fs: Workspace) -> None:
        self._fs = fs

    def _real(self, path: str) -> str:
        return path if path.startswith("/") else f"{self._fs.workdir}/{path}"

    def _workspace_key(self, path: str) -> str:
        fp = self._fs.gate.resolve(self._real(path))
        if fp.area is not Area.WORKSPACE:
            raise PathEscape(t("file.workdirOnly", path=repr(path)))
        return self._fs.objects.key(fp)

    def list(self, *, max_keys: int = 2000) -> tuple[list[dict[str, Any]], bool]:
        prefix = self._fs.layout.key(f"{self._fs.layout.workspace}/")
        files: list[dict[str, Any]] = []
        for page in _paginate(self._fs._s3, self._fs._bucket, prefix):
            for item in page.get("Contents", ()):
                rel = item["Key"].removeprefix(prefix)
                if not rel or rel.endswith("/") or is_hidden(rel):
                    continue
                if len(files) >= max_keys:
                    return files, True
                modified = item.get("LastModified")
                files.append(
                    {
                        "path": rel,
                        "size": int(item.get("Size", 0)),
                        "modified_at": modified.isoformat() if modified else None,
                        "etag": str(item.get("ETag", "")).strip('"') or None,
                    }
                )
        files.sort(key=lambda f: f["path"])
        return files, False

    def open(self, path: str) -> tuple[Any, int]:
        key = self._workspace_key(path)
        try:
            obj = self._fs._s3.get_object(Bucket=self._fs._bucket, Key=key)
        except ClientError as exc:
            if is_missing(exc):
                raise FileNotFoundError(path) from exc
            raise
        return obj["Body"], int(obj.get("ContentLength", 0))

    async def put(self, path: str, data: bytes) -> int:
        if path.endswith("/"):
            raise PathEscape(t("file.uploadPath", path=repr(path)))
        self._workspace_key(path)
        result = await self._fs.aput(self._real(path), data)
        if result.error:
            raise OSError(result.error)
        return len(data)

    def fetch(
        self,
        path: str,
        *,
        byte_range: str | None = None,
        if_none_match: str | None = None,
    ) -> PreviewObject:
        key = self._workspace_key(path)
        kwargs: dict[str, Any] = {"Bucket": self._fs._bucket, "Key": key}
        if byte_range:
            kwargs["Range"] = byte_range
        if if_none_match:
            kwargs["IfNoneMatch"] = if_none_match
        try:
            obj = self._fs._s3.get_object(**kwargs)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in ("304", "NotModified"):
                return PreviewObject(status=304, etag=if_none_match)
            if code in ("416", "InvalidRange"):
                return PreviewObject(status=416)
            if is_missing(exc):
                raise FileNotFoundError(path) from exc
            raise
        return PreviewObject(
            status=206 if obj.get("ContentRange") else 200,
            body=obj["Body"],
            length=int(obj.get("ContentLength", 0)),
            etag=obj.get("ETag"),
            content_range=obj.get("ContentRange"),
        )


@dataclass(frozen=True)
class PreviewObject:
    status: int
    body: Any = None
    length: int = 0
    etag: str | None = None
    content_range: str | None = None


def _paginate(s3: Any, bucket: str, prefix: str) -> Any:
    token: str | None = None
    while True:
        kwargs: dict[str, Any] = {"Bucket": bucket, "Prefix": prefix, "MaxKeys": 1000}
        if token:
            kwargs["ContinuationToken"] = token
        page = s3.list_objects_v2(**kwargs)
        yield page
        token = page.get("NextContinuationToken")
        if not page.get("IsTruncated") or not token:
            return
