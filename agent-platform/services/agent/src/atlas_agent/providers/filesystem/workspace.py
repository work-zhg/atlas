"""一个 run 的文件能力（code-workspace.html · Workspace），实现引擎的 FilesystemProtocol。

每次操作先过路径关卡（PathGate），再由选路（StoreRouter）决定这一次走哪个底层；上层语义（切行、
edit、隐藏文件、截断、上限）只写一份，对两种底层都成立。

    同步方法     只直连对象存储（给图外的调用方：测试、脚本）
    异步方法     按选路：这个人的原生沙箱 READY 时经沙箱，否则直连

用 S3 协议访问：阿里云 OSS 的 S3 兼容端点、MinIO、AWS S3 三者同一份代码；本地开发用 MinIO，生产用
OSS，测试用 moto 的内存桶。boto3 是同步的：同步核心 + asyncio.to_thread。
"""

from __future__ import annotations

import base64
import fnmatch
import logging
import posixpath
from collections.abc import Callable, Iterable
from typing import Any, TypeVar
from uuid import UUID

from atlas_engine.contracts import (
    EDIT_MAX_BYTES,
    SEARCH_MAX_KEYS,
    DeleteResult,
    EditResult,
    ReadResult,
    SearchResult,
    WriteResult,
    create_file_data,
    slice_read_response,
)

from ...domain.workspace_layout import WorkspaceLayout
from .objects import STORAGE_ERRORS
from .paths import FilePath, PathEscape, PathGate
from .router import StoreRouter, WorkspaceRouting
from .stores import FileStore, ObjectStoreFiles

__all__ = ["READ_MAX_BYTES", "FileTooLarge", "Workspace", "is_hidden"]

logger = logging.getLogger(__name__)
T = TypeVar("T")

#: 单次 read 允许取回的对象大小。对象存储没有按行的服务端分页，一次 read 必须把对象取回来再切行 ——
#: 没有上限的话，模型对一个 500MB 的日志调一次 read_file 就会把执行器内存打爆。
#: 超过时返回带替代方案的错误（用 execute 跑 sed/head），不静默截断。
READ_MAX_BYTES = 8 * 1024 * 1024


class FileTooLarge(ValueError):
    """文件超过调用方给的上限：没有读进内存。"""

    def __init__(self, path: str, size: int, limit: int) -> None:
        super().__init__(f"文件 {path} 有 {size} 字节，超过上限 {limit} 字节")
        self.size = size
        self.limit = limit


class Workspace:
    """一个会话的文件。"""

    def __init__(
        self,
        client: Any,
        *,
        bucket: str,
        user_id: UUID | str,
        thread_id: UUID | str,
        workspace_dir: str,
        skills: Iterable[tuple[str, int | str]] = (),
        routing: WorkspaceRouting | None = None,
        space: str | None = None,
    ) -> None:
        """
        Args:
            user_id: 文件主体（以数字员工为权限的会话是数字员工）。进路径 —— 逃逸防护因此同时挡住
                跨用户。
            thread_id: 本会话。它的隐藏目录 .atlas/{会话}/ 用它。
            workspace_dir: 会话的工作目录（相对 files/）。子、孙会话与根会话相同 —— 它们共用同一份
                工作区（委派常常就是「帮我处理这批文件」）。
            skills: 本智能体绑定的技能 (slug, 版本)：文件工具只放行这几个技能目录。
            routing: 沙箱路由。None = 永远直连对象存储（没开沙箱的部署）。
            space: 用的应用工作空间的前缀：给了它，工作区就是它（挂在 /space）。
        """
        self.layout = WorkspaceLayout.of(user_id, thread_id, workspace_dir, space=space)
        self.gate = PathGate(self.layout, skills)
        self.objects = ObjectStoreFiles(client, bucket, self.layout)
        self._router = StoreRouter(self.objects, routing)
        self._s3 = client
        self._bucket = bucket

    @property
    def workdir(self) -> str:
        """所用工作区在沙箱里的路径（模型看到的工作区路径）。"""
        return self.layout.workdir

    def key_of(self, path: str) -> str:
        """模型 / 界面给的路径 → object key（过路径关卡；越界抛 PathEscape）。"""
        return self.objects.key(self.gate.resolve(path))

    async def _routed(
        self,
        fn: Callable[[FileStore], T],
        *,
        refuse: Callable[[str], T] | None,
        failed: Callable[[str], T] | None = None,
    ) -> T:
        """refuse：写操作给出「不可写」的结果。failed：读操作的（不给就把异常抛出去）。

        ★ 对象存储出错也给结果、不抛：抛出去会打断整个 run；更不能说成「没有这个文件」，模型会
          新建一个同名的，把原来的盖掉。
        """
        try:
            return await self._router.run(fn, refuse=refuse)
        except STORAGE_ERRORS as exc:
            report, action = (refuse, "写") if refuse is not None else (failed, "读")
            if report is None:
                raise
            logger.warning("对象存储出错，这次%s没做成：%r", action, exc)
            return report(f"文件暂时不可{action}：文件存储出错了，请稍后重试")

    # ------------------------------------------------------------------ 读

    def read(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return ReadResult(error=str(exc))
        return self._read(fp, path, offset, limit, self.objects)

    async def aread(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        # ★ 越界 / 指向工作区根返回错误结果，不抛：抛出去会打断整个 run（模型读个目录就失败）
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return ReadResult(error=str(exc))
        return await self._routed(
            lambda store: self._read(fp, path, offset, limit, store),
            refuse=None,
            failed=lambda msg: ReadResult(error=msg),
        )

    async def aread_bytes(self, path: str, *, max_bytes: int) -> bytes:
        """整个文件的字节（图表取数用：不按行切、不解码）。和 aread 同一道路径关卡、同一个选路。

        越界抛 PathEscape，不存在抛 FileNotFoundError，超过 max_bytes 抛 FileTooLarge（先看大小，
        不读进内存）。
        """
        fp = self.gate.resolve(path)

        def get(store: FileStore) -> bytes:
            size = store.size(fp)
            if size is None:
                raise FileNotFoundError(path)
            if size > max_bytes:
                raise FileTooLarge(path, size, max_bytes)
            return store.get(fp)

        return await self._routed(get, refuse=None)

    @staticmethod
    def _read(fp: FilePath, path: str, offset: int, limit: int, store: FileStore) -> ReadResult:
        size = store.size(fp)
        if size is None:
            return ReadResult(error=f"File '{path}' not found")
        if size > READ_MAX_BYTES:
            return ReadResult(
                error=(
                    f"File '{path}' is {size} bytes, over the {READ_MAX_BYTES}-byte "
                    f"read limit. Use execute to page through it "
                    f"(e.g. `sed -n '1,200p' {path}`)."
                )
            )
        body = store.get(fp)
        try:
            content = body.decode("utf-8")
        except UnicodeDecodeError:
            # 二进制对象：中间件按 encoding 决定怎么呈现，这里不猜
            return ReadResult(
                file_data=create_file_data(
                    base64.b64encode(body).decode("ascii"), encoding="base64"
                )
            )
        return slice_read_response(create_file_data(content), offset, limit)

    def search(
        self,
        prefix: str,
        *,
        pattern: str | None = None,
        max_keys: int = SEARCH_MAX_KEYS,
    ) -> SearchResult:
        """前缀列举，可选再按文件名 glob 过滤。工作区里的结果是相对工作区的路径，技能给真实路径。

        ★ 不搜索内容 —— 对象存储做不到。工具描述必须写明并指向 execute。
        ★ glob 对真实路径、相对所在根（工作区、技能目录）的路径都试一次：*.md、reports/*.md 都能用。

        pattern 含 ** 时递归列举（不带 delimiter），否则只列一层并把子目录以 common_prefixes
        返回 —— 后者是用 delimiter 模拟出来的，对象存储没有真正的目录。
        """
        try:
            fp = self.gate.resolve_prefix(prefix)
        except PathEscape as exc:
            return SearchResult(error=str(exc))
        return self._search(fp, prefix, pattern, max_keys, self.objects)

    async def asearch(
        self,
        prefix: str,
        *,
        pattern: str | None = None,
        max_keys: int = SEARCH_MAX_KEYS,
    ) -> SearchResult:
        try:
            fp = self.gate.resolve_prefix(prefix)
        except PathEscape as exc:
            return SearchResult(error=str(exc))
        return await self._routed(
            lambda store: self._search(fp, prefix, pattern, max_keys, store),
            refuse=None,
            failed=lambda msg: SearchResult(error=msg),
        )

    def _search(
        self, fp: FilePath, prefix: str, pattern: str | None, max_keys: int, store: FileStore
    ) -> SearchResult:
        recursive = bool(pattern and "**" in pattern)
        # 显式指定了点开头的前缀就是要看它 —— 此时不再过滤
        include_hidden = is_hidden(prefix.lstrip("/"))
        keys: list[str] = []
        prefixes: list[str] = []
        truncated = False
        for page_files, page_dirs in store.pages(fp, recursive=recursive):
            for rel in page_files:
                if rel.endswith("/"):
                    continue  # 目录标记对象（s3fs 建目录时会写一个）—— 不是文件
                shown = self.gate.shown(rel)
                # ★ 默认跳过点开头的条目。不过滤的话模型每次 search("") 都会被它们淹没，
                #   看不见自己的产物。显式给出前缀（search(".x/")）时仍然列得出来
                if not include_hidden and is_hidden(shown):
                    continue
                if pattern and not (
                    _matches(shown, pattern) or _matches(self.gate.local(rel), pattern)
                ):
                    continue
                if len(keys) >= max_keys:
                    truncated = True
                    break
                keys.append(shown)
            for rel in page_dirs:
                shown = self.gate.shown(rel)
                if include_hidden or not is_hidden(shown):
                    prefixes.append(shown)
            if truncated:
                break
        return SearchResult(keys=keys, common_prefixes=prefixes, truncated=truncated)

    # ------------------------------------------------------------------ 写

    def write(self, path: str, content: str) -> WriteResult:
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return WriteResult(error=str(exc))
        return self._write(fp, path, content.encode("utf-8"), self.objects)

    async def awrite(self, path: str, content: str) -> WriteResult:
        return await self.aput(path, content.encode("utf-8"))

    async def aput(self, path: str, data: bytes) -> WriteResult:
        """写一个文件（字节）。界面上传也走这里：和模型的写走同一个选路、同一个写入方。"""
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return WriteResult(error=str(exc))
        return await self._routed(
            lambda store: self._write(fp, path, data, store),
            refuse=lambda msg: WriteResult(error=msg),
        )

    @staticmethod
    def _write(fp: FilePath, path: str, data: bytes, store: FileStore) -> WriteResult:
        store.put(fp, data)
        return WriteResult(path=path)

    def edit(
        self, path: str, old_string: str, new_string: str, *, replace_all: bool = False
    ) -> EditResult:
        """字符串替换 —— read-modify-write。

        ★ 对象存储不能原地改：必须把整个对象取回、替换、整体写回。因此有 EDIT_MAX_BYTES 上限，
          超过时给出可执行的替代方案而不是默默把一个大对象拉进内存。
        """
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return EditResult(error=str(exc))
        return self._edit(fp, path, old_string, new_string, replace_all, self.objects)

    async def aedit(
        self, path: str, old_string: str, new_string: str, *, replace_all: bool = False
    ) -> EditResult:
        try:
            fp = self.gate.resolve(path)
        except PathEscape as exc:
            return EditResult(error=str(exc))
        return await self._routed(
            lambda store: self._edit(fp, path, old_string, new_string, replace_all, store),
            refuse=lambda msg: EditResult(error=msg),
        )

    @staticmethod
    def _edit(
        fp: FilePath,
        path: str,
        old_string: str,
        new_string: str,
        replace_all: bool,
        store: FileStore,
    ) -> EditResult:
        size = store.size(fp)
        if size is None:
            return EditResult(error=f"File '{path}' not found")
        if size > EDIT_MAX_BYTES:
            return EditResult(
                error=(
                    f"File '{path}' is {size} bytes, over the {EDIT_MAX_BYTES}-byte "
                    f"edit limit (object storage cannot edit in place — the whole "
                    f"object must be rewritten). Use execute with sed instead."
                )
            )
        try:
            content = store.get(fp).decode("utf-8")
        except UnicodeDecodeError:
            return EditResult(error=f"File '{path}' is not utf-8 text; cannot edit")

        count = content.count(old_string)
        if count == 0:
            return EditResult(error=f"String not found in '{path}': {old_string!r}")
        if count > 1 and not replace_all:
            return EditResult(
                error=(
                    f"String appears {count} times in '{path}'. "
                    f"Pass replace_all=true, or give a longer unique string."
                )
            )
        updated = (
            content.replace(old_string, new_string)
            if replace_all
            else content.replace(old_string, new_string, 1)
        )
        store.put(fp, updated.encode("utf-8"))
        return EditResult(path=path, occurrences=count if replace_all else 1)

    def delete(self, path: str, *, recursive: bool = False) -> DeleteResult:
        """删除对象；recursive 时先列举前缀再分批删（对象存储没有「目录」）。"""
        try:
            fp = self._delete_target(path, recursive)
        except PathEscape as exc:
            return DeleteResult(error=str(exc))
        return self._delete(fp, path, recursive, self.objects)

    async def adelete(self, path: str, *, recursive: bool = False) -> DeleteResult:
        try:
            fp = self._delete_target(path, recursive)
        except PathEscape as exc:
            return DeleteResult(error=str(exc))
        return await self._routed(
            lambda store: self._delete(fp, path, recursive, store),
            refuse=lambda msg: DeleteResult(error=msg),
        )

    async def adelete_many(self, files: list[str], dirs: list[str]) -> DeleteResult:
        """一次删一批文件和文件夹（连同里面的）：同一个底层里列出要删的，最后一起删。

        已经不在的不算错：要的结果就是它们不在了。
        """
        try:
            targets = [self._delete_target(p, False) for p in files]
            prefixes = [self._delete_target(p, True) for p in dirs]
        except PathEscape as exc:
            return DeleteResult(error=str(exc))

        def run(store: FileStore) -> DeleteResult:
            victims = list(targets)
            # 逐个：两种底层的列举一次都只认一个前缀
            for fp in prefixes:
                for rels, _ in store.pages(fp, recursive=True):
                    victims += [FilePath(fp.area, rel) for rel in rels]
            if victims:
                store.remove(victims)
            return DeleteResult()

        return await self._routed(run, refuse=lambda msg: DeleteResult(error=msg))

    def _delete_target(self, path: str, recursive: bool) -> FilePath:
        if not recursive:
            return self.gate.resolve(path)
        return self.gate.resolve_prefix(path if path.endswith("/") else f"{path}/")

    @staticmethod
    def _delete(fp: FilePath, path: str, recursive: bool, store: FileStore) -> DeleteResult:
        if not recursive:
            if store.size(fp) is None:
                return DeleteResult(error=f"File '{path}' not found")
            store.remove([fp])
            return DeleteResult(path=path)
        victims = [
            FilePath(fp.area, rel) for files, _ in store.pages(fp, recursive=True) for rel in files
        ]
        if not victims:
            return DeleteResult(error=f"Nothing to delete under '{path}'")
        store.remove(victims)
        return DeleteResult(path=path)


def is_hidden(rel_path: str) -> bool:
    """路径的任一段以点开头（按段判断，否则 reports/.draft.md 这种会漏网）。"""
    return any(seg.startswith(".") for seg in rel_path.split("/") if seg)


def _matches(rel_path: str, pattern: str) -> bool:
    """文件名 glob 匹配。**/x 形态跨目录匹配（与 pathlib 的 glob 语义一致），其余按 fnmatch 对整条
    相对路径匹配。"""
    if pattern.startswith("**/"):
        return fnmatch.fnmatch(posixpath.basename(rel_path), pattern[3:]) or fnmatch.fnmatch(
            rel_path, pattern
        )
    return fnmatch.fnmatch(rel_path, pattern)
