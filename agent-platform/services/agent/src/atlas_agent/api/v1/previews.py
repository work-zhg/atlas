from __future__ import annotations

import asyncio
import mimetypes
import posixpath
import re

from atlas_base import localize
from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse
from starlette.concurrency import iterate_in_threadpool

from ...deps import RedisDep, SettingsDep
from ...device.files import DeviceFileError, DeviceFiles, DeviceTarget
from ...device.gateway import DeviceGateway, GatewayUnavailable
from ...i18n import t
from ...providers.filesystem import PathEscape
from ...services.preview import PreviewTokens
from ...settings import Settings

router = APIRouter(prefix="/previews", tags=["previews"])

SANDBOX = "allow-scripts allow-forms allow-modals allow-popups allow-downloads"

_SINGLE_RANGE = re.compile(r"^bytes=\d*-\d*$")

_TYPE_OVERRIDES = {
    ".md": "text/plain",
    ".markdown": "text/plain",
    ".ts": "text/plain",
    ".tsx": "text/plain",
    ".jsx": "text/plain",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".py": "text/plain",
    ".sh": "text/plain",
    ".yaml": "text/plain",
    ".yml": "text/plain",
    ".toml": "text/plain",
    ".log": "text/plain",
}
_TEXTUAL = ("text/", "application/json", "application/xml", "image/svg+xml")


def _content_type(path: str) -> str:
    ext = posixpath.splitext(path)[1].lower()
    ctype = _TYPE_OVERRIDES.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream"
    if ctype.startswith(_TEXTUAL):
        ctype += "; charset=utf-8"
    return ctype


def _security_headers(settings: Settings, *, path: str = "") -> dict[str, str]:
    ancestors = " ".join(settings.cors_origins) or "'none'"
    if path.lower().endswith(".pdf"):
        csp = f"frame-ancestors {ancestors}"
    else:
        csp = f"sandbox {SANDBOX}; frame-ancestors {ancestors}"
    return {
        "Content-Security-Policy": csp,
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Expose-Headers": "Content-Range, Content-Length, ETag",
        "Cache-Control": "no-cache",
    }


def _message(status: int, text: str, settings: Settings) -> Response:
    return Response(
        content=localize(text),
        status_code=status,
        media_type="text/plain; charset=utf-8",
        headers=_security_headers(settings),
    )


@router.get("/{token}/{path:path}", include_in_schema=False)
async def serve_preview(
    token: str,
    path: str,
    request: Request,
    redis: RedisDep,
    settings: SettingsDep,
) -> Response:
    listing = await PreviewTokens(redis, settings).resolve(token)
    if listing is None:
        return _message(410, t("preview.expired"), settings)

    if path == "" or path.endswith("/"):
        path = f"{path}index.html"
    if any(seg.startswith(".") for seg in path.split("/") if seg):
        return _message(404, t("preview.noFile", path=path), settings)

    byte_range = request.headers.get("range")
    if byte_range and not _SINGLE_RANGE.match(byte_range.strip()):
        byte_range = None
    if isinstance(listing, DeviceTarget):
        return await _serve_device(listing, path, request, settings, byte_range=byte_range)
    try:
        obj = await asyncio.to_thread(
            listing.fetch,
            path,
            byte_range=byte_range,
            if_none_match=request.headers.get("if-none-match"),
        )
    except PathEscape:
        return _message(400, t("preview.outside", path=path), settings)
    except FileNotFoundError:
        return _message(404, t("preview.noFile", path=path), settings)

    headers = _security_headers(settings, path=path)
    if obj.etag:
        headers["ETag"] = obj.etag
    if obj.status in (304, 416):
        return Response(status_code=obj.status, headers=headers)

    headers["Content-Length"] = str(obj.length)
    headers["Accept-Ranges"] = "bytes"
    if obj.content_range:
        headers["Content-Range"] = obj.content_range
    return StreamingResponse(
        iterate_in_threadpool(obj.body.iter_chunks(64 * 1024)),
        status_code=obj.status,
        media_type=_content_type(path),
        headers=headers,
    )


async def _serve_device(
    target: DeviceTarget,
    path: str,
    request: Request,
    settings: Settings,
    *,
    byte_range: str | None,
) -> Response:
    limits = await request.app.state.runtime_config.device_file_limits()
    try:
        fetched = await DeviceFiles(DeviceGateway(settings)).fetch(
            target,
            path,
            limit_mb=limits.preview_max_mb,
            byte_range=byte_range,
            if_none_match=request.headers.get("if-none-match"),
        )
    except DeviceFileError as exc:
        return _message(exc.status_code, exc.message, settings)
    except GatewayUnavailable:
        return _message(503, t("preview.gatewayDown"), settings)
    headers = _security_headers(settings, path=path)
    for name in ("ETag", "Last-Modified"):
        if value := fetched.headers.get(name.lower()):
            headers[name] = value
    if fetched.body is None:
        return Response(status_code=fetched.status, headers=headers)
    headers["Content-Length"] = str(fetched.length)
    headers["Accept-Ranges"] = "bytes"
    if value := fetched.headers.get("content-range"):
        headers["Content-Range"] = value
    return StreamingResponse(
        fetched.body,
        status_code=fetched.status,
        media_type=_content_type(path),
        headers=headers,
    )
