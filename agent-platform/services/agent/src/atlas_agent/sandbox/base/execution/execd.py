from __future__ import annotations

import asyncio
import json
import logging
import secrets as _secrets
from typing import TYPE_CHECKING, Any
from urllib.parse import quote
from uuid import UUID

import httpx

from ..lifecycle.runtime import SandboxAccess
from ..lifecycle.server import LifecycleError
from .ledger import ActivityLedger
from .ports import AccessProvider, FileSession
from .values import (
    ACCOUNT_HOME,
    ENV_FILE,
    CommandGone,
    CommandSpec,
    CommandStatus,
    ExecdRejected,
    ExecdUnreachable,
    FileEntry,
    HomeSecrets,
    LogChunk,
    ResourceUsage,
    SandboxActivity,
    SandboxEnv,
    SubmitUnknown,
    UsageScope,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator

__all__ = [
    "TOKEN_HEADER",
    "ExecdChannel",
    "ExecdFileSession",
    "UnwritableEnvValue",
    "env_file_body",
    "write_home_secrets",
]

logger = logging.getLogger(__name__)

TOKEN_HEADER = "X-EXECD-ACCESS-TOKEN"
_TAIL_CURSOR = "EXECD-COMMANDS-TAIL-CURSOR"
_URL_BUDGET = 6000


class ExecdChannel:
    def __init__(
        self,
        runtime: AccessProvider,
        ledger: ActivityLedger,
        *,
        usage_scope: UsageScope = "node",
        timeout_s: float = 30.0,
        files_timeout_s: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        files_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._runtime = runtime
        self._ledger = ledger
        self._usage_scope: UsageScope = usage_scope
        self._timeout = timeout_s
        self._files_timeout = files_timeout_s
        self._transport = transport
        self._files_transport = files_transport
        self._targets: dict[UUID, SandboxAccess] = {}

    async def _target(self, sandbox_uuid: UUID) -> SandboxAccess:
        if (hit := self._targets.get(sandbox_uuid)) is not None:
            return hit
        try:
            target = await self._runtime.access(sandbox_uuid)
        except LifecycleError as exc:
            if exc.status is None or exc.status >= 500:
                raise ExecdUnreachable(f"取沙箱 {sandbox_uuid} 的地址失败：{exc}") from exc
            raise ExecdRejected(f"取沙箱 {sandbox_uuid} 的地址被拒绝：{exc}") from exc
        self._targets[sandbox_uuid] = target
        return target

    def _forget(self, sandbox_uuid: UUID) -> None:
        self._targets.pop(sandbox_uuid, None)

    def _client(self, target: SandboxAccess) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=target.url.rstrip("/"),
            timeout=self._timeout,
            transport=self._transport,
            trust_env=False,
            headers={TOKEN_HEADER: target.token.get_secret_value()},
        )

    async def _request(
        self, sandbox_uuid: UUID, method: str, path: str, **kw: Any
    ) -> httpx.Response:
        target = await self._target(sandbox_uuid)
        try:
            async with self._client(target) as client:
                return await client.request(method, path, **kw)
        except httpx.TransportError as exc:
            self._forget(sandbox_uuid)
            raise ExecdUnreachable(f"连不上沙箱 {sandbox_uuid} 的 execd：{exc}") from exc

    async def ping(self, sandbox_uuid: UUID) -> bool:
        try:
            return (await self._request(sandbox_uuid, "GET", "/ping")).status_code < 500
        except ExecdUnreachable:
            return False

    async def start(self, sandbox_uuid: UUID, cmd: CommandSpec) -> str:
        cmd_id = await self.spawn(sandbox_uuid, cmd)
        await self._ledger.started(sandbox_uuid, cmd_id)
        return cmd_id

    async def spawn(self, sandbox_uuid: UUID, cmd: CommandSpec) -> str:
        target = await self._target(sandbox_uuid)
        body: dict[str, Any] = {"command": cmd.command, "cwd": cmd.cwd, "background": True}
        if cmd.timeout_s:
            body["timeout"] = int(cmd.timeout_s) * 1000
        if cmd.env:
            body["envs"] = dict(cmd.env)
        try:
            return await self._submit(target, body)
        except httpx.TransportError as exc:
            self._forget(sandbox_uuid)
            raise SubmitUnknown(f"提交途中和沙箱 {sandbox_uuid} 断开：命令可能已经开始") from exc

    async def _submit(self, target: SandboxAccess, body: dict[str, Any]) -> str:
        async with (
            self._client(target) as client,
            client.stream("POST", "/command", json=body) as resp,
        ):
            if resp.status_code >= 400:
                text = (await resp.aread()).decode(errors="replace")[:300]
                raise ExecdRejected(f"execd 返回 {resp.status_code}：{text}")
            async for event in _events(resp.aiter_lines()):
                if event.get("type") == "init":
                    return str(event["text"])
                if event.get("type") == "error":
                    raise ExecdRejected(f"execd 拒绝执行：{event}")
        raise SubmitUnknown("没收到 init 事件：命令可能已经开始，结果未知")

    async def read(self, sandbox_uuid: UUID, cmd_id: str, cursor: int) -> LogChunk:
        resp = await self._request(
            sandbox_uuid, "GET", f"/command/{cmd_id}/logs", params={"cursor": cursor}
        )
        if resp.status_code in (400, 404):
            await self._ledger.finished(sandbox_uuid, cmd_id)
            raise CommandGone(cmd_id)
        _raise_for(resp)
        return LogChunk(
            resp.content, int(resp.headers.get(_TAIL_CURSOR, cursor + len(resp.content)))
        )

    async def status(self, sandbox_uuid: UUID, cmd_id: str) -> CommandStatus:
        try:
            status = await self._status(sandbox_uuid, cmd_id)
        except CommandGone:
            await self._ledger.finished(sandbox_uuid, cmd_id)
            raise
        if not status.running:
            await self._ledger.finished(sandbox_uuid, cmd_id)
        return status

    async def confirm_running(self, sandbox_uuid: UUID, cmd_id: str) -> None:
        await self._ledger.still_running(sandbox_uuid, cmd_id)

    async def _status(self, sandbox_uuid: UUID, cmd_id: str) -> CommandStatus:
        resp = await self._request(sandbox_uuid, "GET", f"/command/status/{cmd_id}")
        if resp.status_code == 404:
            raise CommandGone(cmd_id)
        _raise_for(resp)
        body = resp.json() or {}
        code = body.get("exit_code")
        return CommandStatus(
            running=bool(body.get("running")),
            exit_code=int(code) if code is not None else None,
            error=str(body.get("error") or "") or None,
        )

    async def interrupt(self, sandbox_uuid: UUID, cmd_id: str) -> None:
        await self._request(sandbox_uuid, "DELETE", "/command", params={"id": cmd_id})

    async def usage(self, sandbox_uuid: UUID) -> ResourceUsage | None:
        try:
            resp = await self._request(sandbox_uuid, "GET", "/metrics")
            resp.raise_for_status()
            return ResourceUsage(float(resp.json()["cpu_used_pct"]), self._usage_scope)
        except (ExecdUnreachable, httpx.HTTPError, KeyError, TypeError, ValueError):
            return None

    async def activity(self, sandbox_uuid: UUID) -> SandboxActivity:
        alive: set[str] = set()
        # 逐个：execd 一次只能问一条命令；一个沙箱里同时在跑的就几条
        for cmd_id in await self._ledger.running(sandbox_uuid):
            try:
                running = (await self._status(sandbox_uuid, cmd_id)).running
            except CommandGone:
                running = False
            except Exception:
                alive.add(cmd_id)
                continue
            if running:
                alive.add(cmd_id)
            else:
                await self._ledger.drop(sandbox_uuid, cmd_id)
        return SandboxActivity(frozenset(alive), await self._ledger.last_active(sandbox_uuid))

    async def open_files(self, sandbox_uuid: UUID, *, activity: bool = True) -> FileSession:
        target = await self._target(sandbox_uuid)
        if activity:
            await self._ledger.touch(sandbox_uuid)
        return ExecdFileSession(
            target.url,
            target.token.get_secret_value(),
            timeout_s=self._files_timeout,
            transport=self._files_transport,
        )

    async def put_home_secrets(
        self,
        sandbox_uuid: UUID,
        secrets: HomeSecrets,
        *,
        home: str = ACCOUNT_HOME,
        files_home: str | None = None,
    ) -> None:
        files = await self.open_files(sandbox_uuid)
        try:
            await asyncio.to_thread(write_home_secrets, files, home, secrets, files_home=files_home)
        finally:
            files.close()

    async def put_env(self, sandbox_uuid: UUID, env: SandboxEnv, *, path: str = ENV_FILE) -> None:
        files = await self.open_files(sandbox_uuid)
        try:
            body = env_file_body(env).encode()
            await asyncio.to_thread(_write_env, files, path, body)
        finally:
            files.close()


class ExecdFileSession:
    def __init__(
        self,
        url: str,
        token: str,
        *,
        timeout_s: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            base_url=url.rstrip("/"),
            timeout=timeout_s,
            transport=transport,
            trust_env=False,
            headers={TOKEN_HEADER: token},
        )

    def close(self) -> None:
        self._client.close()

    def _info(self, path: str) -> dict[str, Any] | None:
        resp = self._client.get("/files/info", params={"path": path})
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        info = (resp.json() or {}).get(path)
        return info if isinstance(info, dict) else None

    def size(self, path: str) -> int | None:
        info = self._info(path)
        if not info or info.get("type", "file") != "file":
            return None
        return int(info.get("size", 0))

    def exists(self, path: str) -> bool:
        return self._info(path) is not None

    def download(self, path: str) -> bytes | None:
        resp = self._client.get("/files/download", params={"path": path})
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.content

    def upload(self, path: str, data: bytes, *, mode: int = 644) -> None:
        metadata = json.dumps({"path": path, "mode": mode})
        files: list[tuple[str, Any]] = [
            ("metadata", ("metadata", metadata, "application/json")),
            ("file", (path.rsplit("/", 1)[-1] or "file", data, "application/octet-stream")),
        ]
        self._client.post("/files/upload", files=files).raise_for_status()

    def search(self, directory: str) -> list[FileEntry]:
        resp = self._client.get("/files/search", params={"path": directory, "pattern": "**"})
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        return [
            FileEntry(str(f["path"]), int(f.get("size", 0)))
            for f in resp.json() or []
            if f.get("type", "file") == "file"
        ]

    def remove(self, paths: list[str]) -> None:
        for batch in _url_batches(paths):
            self._client.delete("/files", params=[("path", p) for p in batch]).raise_for_status()

    def mkdir(self, path: str, *, mode: int = 0) -> None:
        self._client.post("/directories", json={path: {"mode": mode}}).raise_for_status()

    def rename(self, src: str, dest: str) -> None:
        self._client.post("/files/mv", json=[{"src": src, "dest": dest}]).raise_for_status()

    def rmtree(self, path: str) -> None:
        self._client.delete("/directories", params={"path": path}).raise_for_status()


def _url_batches(paths: list[str]) -> Iterator[list[str]]:
    batch: list[str] = []
    used = 0
    for path in paths:
        size = len(quote(path, safe="")) + len("path=&")
        if batch and used + size > _URL_BUDGET:
            yield batch
            batch, used = [], 0
        batch.append(path)
        used += size
    if batch:
        yield batch


def write_home_secrets(
    files: FileSession, home: str, secrets: HomeSecrets, *, files_home: str | None = None
) -> None:
    target = f"{home.rstrip('/')}/{secrets.dir.strip('/')}"
    parent, name = target.rsplit("/", 1)
    if not secrets.files:
        files.rmtree(target)
    else:
        tag = _secrets.token_hex(4)
        staging, retired = f"{parent}/.{name}.new-{tag}", f"{parent}/.{name}.old-{tag}"
        files.mkdir(parent, mode=700)
        files.mkdir(staging, mode=700)
        try:
            for f in secrets.files:
                content = f.content.get_secret_value().encode()
                files.upload(f"{staging}/{f.name}", content, mode=f.mode)
            if files.exists(target):
                try:
                    files.rename(target, retired)
                except httpx.HTTPStatusError:
                    logger.info("%s 在挪开前已被另一轮换掉", target)
            try:
                files.rename(staging, target)
            except httpx.HTTPStatusError:
                if not files.exists(target):
                    raise
                logger.info("%s 已被同一主体的另一轮换上，用它的", target)
        finally:
            files.rmtree(staging)
            files.rmtree(retired)
        if secrets.include is not None:
            config, line = secrets.include
            _ensure_first_line(files, f"{home.rstrip('/')}/{config.strip('/')}", line)
    if secrets.manifest is not None:
        _write_placed(files, (files_home or home).rstrip("/"), secrets)


def _write_placed(files: FileSession, base: str, secrets: HomeSecrets) -> None:
    assert secrets.manifest is not None
    manifest = f"{base}/{secrets.manifest.strip('/')}"
    raw = files.download(manifest) or b""
    before = {p for p in raw.decode("utf-8", errors="replace").splitlines() if _home_relative(p)}
    now = [f.name for f in secrets.placed]
    if not before and not now:
        return
    files.mkdir(manifest.rsplit("/", 1)[0], mode=700)
    union = sorted(before | set(now))
    if union != sorted(before):
        files.upload(manifest, ("\n".join(union) + "\n").encode(), mode=600)
    stale = sorted(before - set(now))
    if stale:
        try:
            files.remove([f"{base}/{p}" for p in stale])
        except httpx.HTTPStatusError:
            logger.info("删上一轮的凭据文件时有的已经不在了：%s", stale)
    for f in secrets.placed:
        path = f"{base}/{f.name}"
        folder = path.rsplit("/", 1)[0]
        if folder != base:
            files.mkdir(folder)
        files.upload(path, f.content.get_secret_value().encode(), mode=f.mode)
    files.upload(manifest, ("\n".join(sorted(now)) + "\n" if now else "").encode(), mode=600)


def _home_relative(path: str) -> bool:
    parts = path.strip().split("/")
    return bool(path.strip()) and not path.startswith("/") and ".." not in parts and "" not in parts


class UnwritableEnvValue(ValueError):
    pass


def env_file_body(env: SandboxEnv) -> str:
    lines = []
    for key, secret in env.vars.items():
        value = secret.get_secret_value()
        if "\x00" in value or ("'" in value and "$" in value):
            raise UnwritableEnvValue(f"环境变量 {key} 的值写不进命令环境")
        if "'" not in value:
            lines.append(f"{key}='{value}'")
            continue
        escaped = (
            value.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\r", "\\r")
            .replace("\t", "\\t")
        )
        lines.append(f'{key}="{escaped}"')
    return "".join(f"{line}\n" for line in lines)


def _write_env(files: FileSession, path: str, body: bytes) -> None:
    files.mkdir(path.rsplit("/", 1)[0], mode=700)
    files.upload(path, body, mode=600)


def _ensure_first_line(files: FileSession, path: str, line: str) -> None:
    raw = files.download(path)
    lines = raw.decode("utf-8", errors="replace").splitlines() if raw else []
    if lines and lines[0].strip() == line:
        return
    rest = [x for x in lines if x.strip() != line]
    files.upload(path, ("\n".join([line, *rest]) + "\n").encode(), mode=600)


def _raise_for(resp: httpx.Response) -> None:
    if resp.status_code >= 400:
        raise ExecdRejected(f"execd 返回 {resp.status_code}：{resp.text[:300]}")


async def _events(lines: AsyncIterator[str]) -> AsyncIterator[dict[str, Any]]:
    async for raw in lines:
        line = raw.strip()
        if line.startswith("data:"):
            line = line[5:].strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event
