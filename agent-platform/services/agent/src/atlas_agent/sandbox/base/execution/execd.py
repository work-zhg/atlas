"""SandboxExec 和 FileSession 的 execd 实现（防腐层）。

    ExecdChannel       按 sandbox_uuid 经生命周期的 access 取 execd 的地址和令牌（进程内缓存，
                       连不上就作废重取）；后台提交、起常驻服务、游标读、状态、中断、指标；顺带记活动
    ExecdFileSession   /files/info、/files/download、/files/upload、/files/search、DELETE /files、
                       /files/mv、/directories
    write_home_secrets 私密文件（HomeSecrets）整份覆盖写进家目录：只走文件接口，内容不进命令行
    env_file_body      命令环境（SandboxEnv）翻成 execd 环境文件的写法

execd 的协议细节都在这里翻译：
★ 命令只走后台模式：前台命令在连接断开时会被 SIGKILL（上游 runtime/command.go）；后台命令不随连接
  走，完成后输出保留 24 小时，断线后用同一个 id 和游标接着读。
★ 读到 SSE 里的 init 事件才算提交成功；之前断开翻成 SubmitUnknown（命令可能已经开始）。
★ 游标只用服务端给的值（响应头 EXECD-COMMANDS-TAIL-CURSOR）：规范说是行号，实现是字节偏移。
★ 不认识的命令有两种回法（状态 404、日志 400），都翻成 CommandGone。
★ 没有「列出命令」的接口：提交时把 id 记进账本，查活动时逐个查 status 确认。
"""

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
#: 一次请求的查询串最多多长（编码后的字节数）：httpx 超过 64 KB 直接拒绝，经代理时多半是 8 KB
_URL_BUDGET = 6000


class ExecdChannel:
    """SandboxExec 的实现。一个进程一个，多个会话共用（缓存按 sandbox_uuid）。"""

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

    # ------------------------------------------------------------------ 地址和令牌

    async def _target(self, sandbox_uuid: UUID) -> SandboxAccess:
        """缓存命中就用；没有就经 access 取（沙箱不在抛 SandboxGone）。

        ★ lifecycle server 连不上或回 5xx：翻成 ExecdUnreachable，和连不上 execd 同一类 —— 跟随接着
          重试、提交报不可用。只有它说「不存在」（404，access 已翻成 SandboxGone）才是沙箱没了；
          其余 4xx 是拒绝，翻成 ExecdRejected。
        """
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
            self._forget(sandbox_uuid)  # 下一次重新解析：沙箱可能换了地址，也可能已经没了
            raise ExecdUnreachable(f"连不上沙箱 {sandbox_uuid} 的 execd：{exc}") from exc

    # ------------------------------------------------------------------ 命令

    async def ping(self, sandbox_uuid: UUID) -> bool:
        """execd 回话（任何非 5xx）就算就绪。沙箱刚建好时 execd 可能还没起来。"""
        try:
            return (await self._request(sandbox_uuid, "GET", "/ping")).status_code < 500
        except ExecdUnreachable:
            return False

    async def start(self, sandbox_uuid: UUID, cmd: CommandSpec) -> str:
        """后台提交，读到 init 事件就返回命令 id；此后命令和这条连接无关。记进活动账本。"""
        cmd_id = await self.spawn(sandbox_uuid, cmd)
        await self._ledger.started(sandbox_uuid, cmd_id)
        return cmd_id

    async def spawn(self, sandbox_uuid: UUID, cmd: CommandSpec) -> str:
        """起一个常驻服务（如会话的 bridge）：同样后台提交，但不记活动 —— 它一直在跑，记了的话
        沙箱永远不闲置；它的活动由它服务的业务自己判断（CLI 看 run 的状态）。"""
        target = await self._target(sandbox_uuid)
        body: dict[str, Any] = {"command": cmd.command, "cwd": cmd.cwd, "background": True}
        if cmd.timeout_s:
            body["timeout"] = int(cmd.timeout_s) * 1000  # 毫秒；省略 = 不限
        if cmd.env:
            body["envs"] = dict(cmd.env)
        try:
            return await self._submit(target, body)
        except httpx.TransportError as exc:
            self._forget(sandbox_uuid)
            # ★ 请求可能已经到了 execd：不重试，交给上层告诉模型先检查现场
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
        """游标之后的输出和下一个游标。★ 命令在跑时本来就算忙，读输出不记活动。"""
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
        """是否在跑、退出码、启动错误。查到已结束或 CommandGone 时从账本划掉并记一次活动。"""
        try:
            status = await self._status(sandbox_uuid, cmd_id)
        except CommandGone:
            await self._ledger.finished(sandbox_uuid, cmd_id)
            raise
        if not status.running:
            await self._ledger.finished(sandbox_uuid, cmd_id)
        return status

    async def confirm_running(self, sandbox_uuid: UUID, cmd_id: str) -> None:
        """跟随方确认命令还在跑：在活动账本里再登记一次（幂等），Redis 丢过数据也能补回来。

        ★ 不放进 status：常驻服务（会话的 bridge）也查 status，它不能被记成在跑的命令，否则沙箱
          永远不闲置。
        """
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
        """execd 先 SIGTERM 整个进程组，宽限后 SIGKILL。"""
        await self._request(sandbox_uuid, "DELETE", "/command", params={"id": cmd_id})

    async def usage(self, sandbox_uuid: UUID) -> ResourceUsage | None:
        """CPU 使用率和统计口径；取不到返回 None。"""
        try:
            resp = await self._request(sandbox_uuid, "GET", "/metrics")
            resp.raise_for_status()
            return ResourceUsage(float(resp.json()["cpu_used_pct"]), self._usage_scope)
        except (ExecdUnreachable, httpx.HTTPError, KeyError, TypeError, ValueError):
            return None

    # ------------------------------------------------------------------ 活动

    async def activity(self, sandbox_uuid: UUID) -> SandboxActivity:
        """账本里的命令逐个向 execd 确认：跑完的、不认识的划掉（不算活动），问不到就当它还在跑。

        ★ 运行不设上限：宁可晚回收，也不能把正在跑的命令连同沙箱一起删掉。
        """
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

    # ------------------------------------------------------------------ 文件

    async def open_files(self, sandbox_uuid: UUID, *, activity: bool = True) -> FileSession:
        """异步（要先取地址和令牌），返回的会话是同步的。打开文件算一次活动。

        activity=False：只是读（如打开会话页列工作区文件），不推迟闲置回收 —— 原先人只要开着页面，
        沙箱就一直回收不了（多人验证 2026-12-14 #11）。读不需要沙箱活着，回收后直接读对象存储。
        """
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
        """私密文件整份覆盖写进家目录（见 write_home_secrets）。文件接口出错抛 httpx.HTTPError。

        files_home：散放的文件写到哪个家目录（不给 = home）。会话 Pod 的 HOME 是 /tmp/home，
        npm、kubectl 这类工具按 $HOME 找配置；平台目录（ssh）仍按 passwd 里的家目录写。
        """
        files = await self.open_files(sandbox_uuid)
        try:
            await asyncio.to_thread(write_home_secrets, files, home, secrets, files_home=files_home)
        finally:
            files.close()

    async def put_env(self, sandbox_uuid: UUID, env: SandboxEnv, *, path: str = ENV_FILE) -> None:
        """整份覆盖 execd 的命令环境文件：之后提交的每条命令都带上这些变量；空的等于清空。

        ★ 直接覆盖写，不先写临时文件再改名：execd 改名时目标存在就拒绝，先删再改名中间也有一瞬间
          没有文件。覆盖写只在写的那一下读到半截，而同一个主体每轮写的内容都一样。
        """
        files = await self.open_files(sandbox_uuid)
        try:
            body = env_file_body(env).encode()
            await asyncio.to_thread(_write_env, files, path, body)
        finally:
            files.close()


class ExecdFileSession:
    """FileSession 的 execd 实现。路径是沙箱里的绝对路径（/workspace/…）。404 翻成不存在。"""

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
        """文件大小；不存在（或不是文件）返回 None。"""
        info = self._info(path)
        if not info or info.get("type", "file") != "file":
            return None
        return int(info.get("size", 0))

    def exists(self, path: str) -> bool:
        """文件或目录在不在。"""
        return self._info(path) is not None

    def download(self, path: str) -> bytes | None:
        resp = self._client.get("/files/download", params={"path": path})
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.content

    def upload(self, path: str, data: bytes, *, mode: int = 644) -> None:
        """返回时文件已经 close：写穿式挂载下已经落盘。mode 是八进制写法（600、644）。"""
        metadata = json.dumps({"path": path, "mode": mode})
        files: list[tuple[str, Any]] = [
            ("metadata", ("metadata", metadata, "application/json")),
            ("file", (path.rsplit("/", 1)[-1] or "file", data, "application/octet-stream")),
        ]
        self._client.post("/files/upload", files=files).raise_for_status()

    def search(self, directory: str) -> list[FileEntry]:
        """目录下（递归）的全部文件。目录不存在返回空。"""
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
        """删一批文件。路径在查询串里：按 URL 长度分批，一个文件夹里有几千个文件也删得掉。"""
        for batch in _url_batches(paths):
            self._client.delete("/files", params=[("path", p) for p in batch]).raise_for_status()

    def mkdir(self, path: str, *, mode: int = 0) -> None:
        """建目录（连同不存在的上级），已有也算成功。mode 只用在新建的这一级上；0 = 不改。"""
        self._client.post("/directories", json={path: {"mode": mode}}).raise_for_status()

    def rename(self, src: str, dest: str) -> None:
        """改名。★ execd 在目标已存在时拒绝（不覆盖）：要换掉一个目录，先把旧的挪开。"""
        self._client.post("/files/mv", json=[{"src": src, "dest": dest}]).raise_for_status()

    def rmtree(self, path: str) -> None:
        """删目录连同里面的一切；不存在也算成功。"""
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
    """私密文件整份覆盖写进 home/secrets.dir，再确保 include 那一行在配置文件第一行；散放的文件按
    清单写到 files_home（不给 = home）下各自的位置。

    先在旁边建一个只有自己能进（700）的临时目录、写好文件和权限，再把旧目录挪开、新目录改名换上、
    删掉旧的：ssh 不会读到写了一半的 config，也不会出现新私钥配旧 config。没有文件直接删目录。

    ★ execd 改名时目标存在就拒绝，所以「挪开旧的」和「换上新的」是两步，中间有一瞬间目录不在
      （这一瞬间启动的 ssh 读不到平台的配置，等于没配）。
    ★ 同一个沙箱可能同时有两轮在写（以人为权限的沙箱按人共享）：写的是同一个主体的密钥，谁后换上
      都行；自己换上时发现已经被另一轮换上了，就用它的。
    """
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
    """散放的文件：先把清单记成「上一轮的 ∪ 这一轮的」，删掉这一轮不再有的，写这一轮的，最后清单
    只留这一轮的。中途停下，下一轮照清单补齐，不会漏删。

    ★ 清单在沙箱里，智能体改得了：读回来的路径只认 HOME 下的相对路径，不认 .. 和绝对路径。
    """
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
    """这个值写不进 execd 的环境文件：同时有单引号和 $（双引号写法里 $ 会被展开），或者有 NUL。"""


def env_file_body(env: SandboxEnv) -> str:
    """SandboxEnv → execd 环境文件（EXECD_ENVS）。

    值不带单引号就写成 KEY='值'：execd 原样读（可以跨行、不展开 $）。带单引号的写成双引号形式、
    转义 \\ \" 和换行；这种写法里 $NAME 会被展开，所以同时有单引号和 $ 的值写不进来（凭据的
    类型规则在添加时就拒绝了，这里再挡一次）。
    """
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
    """配置文件第一行是 line；别处有同样的一行就去掉（挪到第一行）。别的内容原样保留。"""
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
    """execd 的 SSE 事件。兼容带 `data:` 前缀与不带前缀（逐行 JSON）两种写法。"""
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
