from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from pydantic import BaseModel

from ..db.models import Device, Thread
from ..errors import AppError, NotFound
from ..i18n import t
from ..repositories.device import DeviceRepository
from .gateway import DeviceGateway, DeviceStatus, FileResponse, message_of

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "ChangeList",
    "DeviceFileError",
    "DeviceFiles",
    "DeviceTarget",
    "DirPage",
    "FileAccessPolicy",
    "FileFetch",
    "FileLimits",
    "FileTooLarge",
    "ProjectList",
]

_MB = 1024 * 1024


class DeviceFileError(AppError):
    status_code = 409
    code = "DEVICE_FILES_ERROR"

    def __init__(self, message: str, *, status: int = 409, code: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status
        if code is not None:
            self.code = code


class FileTooLarge(DeviceFileError):
    def __init__(self, size: int, limit_mb: int, *, download: bool) -> None:
        mb = f"{size / _MB:.1f}"
        super().__init__(
            t(
                "device.downloadTooLarge",
                size=mb,
                limit_mb=limit_mb,
            )
            if download
            else t(
                "device.previewTooLarge",
                size=mb,
                limit_mb=limit_mb,
            ),
            status=413,
            code="FILE_TOO_LARGE",
        )


@dataclass(frozen=True)
class FileLimits:
    preview_max_mb: int = 20
    download_max_mb: int = 200


@dataclass
class FileFetch:
    status: int
    headers: dict[str, str]
    body: AsyncIterator[bytes] | None
    _response: FileResponse | None = None

    @property
    def length(self) -> int:
        return int(self.headers.get("content-length") or 0)

    async def aclose(self) -> None:
        if self._response is not None:
            await self._response.aclose()


class FileAccessPolicy:
    @staticmethod
    def check(requester: UUID | None, thread: Thread, device: Device | None) -> Device:
        if requester is not None and requester != thread.created_by_uuid:
            raise NotFound(t("chat.missing"))
        if device is None or device.owner_uuid != thread.created_by_uuid:
            raise DeviceFileError(t("device.chatNotYours"), status=403, code="DEVICE_FORBIDDEN")
        if device.status != "active":
            raise DeviceFileError(
                t("device.filesRevoked", device_name=device.name),
                status=410,
                code="DEVICE_REVOKED",
            )
        return device


type ChangeStatus = Literal["A", "M", "D", "R"]


class ChangeEntry(BaseModel):
    """一条改动。删除的（D）只有路径，不能预览。"""

    path: str
    status: ChangeStatus
    size: int | None = None
    modified_at: float | None = None
    version: str | None = None


class ChangeList(BaseModel):
    """还没提交的改动（相对最近一次提交），包括电脑主人自己改的，不精确对应这个会话做了什么。"""

    is_repo: bool = False
    entries: list[ChangeEntry] = []


class DirEntry(BaseModel):
    """目录里的一项；目录没有大小和版本。"""

    name: str
    is_dir: bool = False
    size: int | None = None
    modified_at: float | None = None
    version: str | None = None


class DirPage(BaseModel):
    """一层目录。以点开头的不列；一层太多时只给前面一部分（truncated）。"""

    entries: list[DirEntry] = []
    truncated: bool = False


class ProjectChoice(BaseModel):
    """可选的已有项目：允许目录下一层的子目录名和是不是 git 仓库，不往下展开、不读内容。"""

    name: str
    path: str
    is_repo: bool = False


class ProjectRoot(BaseModel):
    """本机允许的一个目录，和它下面能选的项目。"""

    root: str
    exists: bool = False
    entries: list[ProjectChoice] = []
    truncated: bool = False


class ProjectList(BaseModel):
    roots: list[ProjectRoot] = []


@dataclass(frozen=True)
class DeviceTarget:
    owner_uuid: UUID
    device_uuid: UUID
    project_dir: str
    name: str = ""

    def to_json(self) -> dict[str, str]:
        return {
            "owner_id": str(self.owner_uuid),
            "device": str(self.device_uuid),
            "project_dir": self.project_dir,
            "device_name": self.name,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> DeviceTarget:
        return cls(
            UUID(data["owner_id"]),
            UUID(data["device"]),
            str(data["project_dir"]),
            str(data.get("device_name") or ""),
        )


class DeviceFiles:
    def __init__(self, gateway: DeviceGateway, session: AsyncSession | None = None) -> None:
        self._gateway = gateway
        self._devices = DeviceRepository(session) if session is not None else None

    async def target(self, requester: UUID | None, thread: Thread) -> DeviceTarget:
        assert self._devices is not None, "核对归属要数据库会话"
        if thread.device_uuid is None or not thread.device_project_dir:
            raise DeviceFileError(t("device.noFolderYet"), status=404, code="NO_DEVICE_DIR")
        device = FileAccessPolicy.check(
            requester, thread, await self._devices.get(thread.device_uuid)
        )
        return DeviceTarget(
            thread.created_by_uuid, device.device_uuid, thread.device_project_dir, device.name
        )

    async def changes(self, target: DeviceTarget) -> ChangeList:
        status = await self._status(target)
        body = await self._json(status, "changes", project_dir=target.project_dir)
        return ChangeList.model_validate(body)

    async def list_dir(self, target: DeviceTarget, path: str) -> DirPage:
        status = await self._status(target)
        body = await self._json(status, "list", project_dir=target.project_dir, path=path)
        return DirPage.model_validate(body)

    async def fetch(
        self,
        target: DeviceTarget,
        path: str,
        *,
        limit_mb: int,
        download: bool = False,
        byte_range: str | None = None,
        if_none_match: str | None = None,
    ) -> FileFetch:
        status = await self._status(target)
        resp = await self._gateway.files(
            status,
            "fetch",
            project_dir=target.project_dir,
            path=path,
            byte_range=byte_range,
            if_none_match=if_none_match,
        )
        if resp.stream is None:
            if resp.status == 304:
                return FileFetch(304, resp.headers, None)
            raise _error_of(resp, status)
        fetched = FileFetch(resp.status, resp.headers, resp.stream, resp)
        if fetched.length > limit_mb * _MB:
            await fetched.aclose()
            raise FileTooLarge(fetched.length, limit_mb, download=download)
        return fetched

    async def _status(self, target: DeviceTarget) -> DeviceStatus:
        status = await self._gateway.presence(str(target.device_uuid))
        if status is None:
            raise DeviceFileError(
                t("device.filesOffline", name=target.name),
                code="DEVICE_OFFLINE",
            )
        if status.owner != str(target.owner_uuid):
            raise DeviceFileError(t("device.notYours"), status=403, code="DEVICE_FORBIDDEN")
        return status

    async def _json(self, status: DeviceStatus, op: str, **params: Any) -> dict[str, Any]:
        resp = await self._gateway.files(status, op, **params)
        if resp.status != 200 or not isinstance(resp.body, dict):
            raise _error_of(resp, status)
        return resp.body


def _error_of(resp: FileResponse, status: DeviceStatus) -> DeviceFileError:
    if resp.status == 503:
        return DeviceFileError(
            t("device.filesOffline", name=status.name),
            code="DEVICE_OFFLINE",
        )
    return DeviceFileError(
        message_of(resp.body),
        status=resp.status if 400 <= resp.status < 500 else 502,
    )
