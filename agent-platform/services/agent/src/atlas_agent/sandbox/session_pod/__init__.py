from __future__ import annotations

import asyncio
import logging
import shlex
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, NamedTuple, Protocol, runtime_checkable
from uuid import UUID

import httpx
from atlas_host import HEADER_SESSION

from ...domain.cli_adapters import CliImageMissing, CliModel, cli_adapter
from ...domain.workspace_layout import DATA_MOUNT, HOME_CLAUDE, SPACE_MOUNT, WorkspaceLayout
from ..base.execution.ports import SandboxExec
from ..base.execution.values import ENV_FILE, CommandGone, CommandSpec
from ..base.lifecycle.runtime import DestroyReason, SandboxRuntime
from ..base.lifecycle.spec import CreateSpec, Labels, Resources, Volume
from ..base.network.egress import CredentialProxyOff, EgressControl
from ..base.network.policy import MitmTrust, NetworkPolicy
from ..provisioning.model import BizRef, BizType, SandboxRef, Sharing, Subject
from ..provisioning.service import SandboxProvisioning, SandboxUnavailableError

if TYPE_CHECKING:
    from atlas_engine.contracts.spec import CliSpec

    from ...credentials.delivery import TurnCredentials
    from ...db.models import Thread
    from ...settings import Settings

__all__ = [
    "CLI_TEMPLATE",
    "BridgeLauncher",
    "CliPodKind",
    "PodEndpoint",
    "PodProvider",
    "PodRequest",
    "SessionPods",
]

logger = logging.getLogger(__name__)

CLI_TEMPLATE = "cli"
LOCAL_HOME = "/tmp/home"
BRIDGE_DIR = "/tmp/atlas-bridge"
SERVICE_TOKEN_ENV = "ATLAS_BRIDGE_TOKEN"
MODEL_KEY_ENV = "ATLAS_MODEL_KEY"
_AGENT_ENV_BASE = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "TERM")


class PodEndpoint(NamedTuple):
    url: str
    token: str


@runtime_checkable
class PodProvider(Protocol):
    async def ensure(
        self,
        thread: Thread,
        cli: CliSpec,
        *,
        model: CliModel | None = None,
        credentials: TurnCredentials | None = None,
        browser: bool = False,
        agent_env: Mapping[str, str] | None = None,
    ) -> PodEndpoint: ...


@dataclass(frozen=True)
class PodRequest:
    thread_uuid: UUID
    workspace_dir: str
    user_uuid: UUID
    cli: CliSpec
    model: CliModel | None = None
    credentials: TurnCredentials | None = None
    browser: bool = False
    agent_env: Mapping[str, str] = field(default_factory=dict)
    space: str | None = None
    tree: UUID | None = None

    @property
    def credential_proxy(self) -> bool:
        return not self.browser

    @property
    def layout(self) -> WorkspaceLayout:
        return WorkspaceLayout.of(
            self.user_uuid, self.thread_uuid, self.workspace_dir, space=self.space
        )


def _git_env(trust: MitmTrust | None) -> dict[str, str]:
    env = {
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_COUNT": "2",
        "GIT_CONFIG_KEY_0": "init.defaultBranch",
        "GIT_CONFIG_VALUE_0": "master",
        "GIT_CONFIG_KEY_1": "pull.rebase",
        "GIT_CONFIG_VALUE_1": "true",
    }
    if trust is not None:
        env |= trust.env()
    return env


class CliPodKind:
    biz_type = BizType.CLI_AGENT

    def __init__(
        self,
        settings: Settings,
        egress: EgressControl,
        exec: SandboxExec,
    ) -> None:
        self._settings = settings
        self._egress = egress
        self._exec = exec

    async def admit(self, req: PodRequest) -> None:
        if not req.cli.image:
            raise CliImageMissing()

    def share(self, req: PodRequest) -> Sharing:
        key = "browser" if req.browser else "cred-proxy"
        if req.tree is not None:
            key += f"|tree:{req.tree}"
        return Sharing(key, self._settings.cli_sessions_per_pod)

    def build(self, req: PodRequest, biz: BizRef) -> CreateSpec:
        s = self._settings
        network = NetworkPolicy.allow_all()
        if req.credential_proxy:
            network = network.with_credentials()
        return CreateSpec(
            template=CLI_TEMPLATE,
            image=req.cli.image,
            entrypoint=("tail", "-f", "/dev/null"),
            network=network,
            resources=Resources(
                s.cli_cpu_request,
                s.cli_cpu_limit,
                s.cli_memory_request,
                s.cli_memory_limit,
                s.cli_ephemeral_storage_limit,
            ),
            env={
                "EXECD_INIT": "1",
                "EXECD_ENVS": ENV_FILE,
                "TMPDIR": "/tmp",
                "HOME": LOCAL_HOME,
            },
            service_token_env=SERVICE_TOKEN_ENV,
            volumes=self._volumes(req.layout),
            labels=Labels.of(user=str(biz.user_uuid)),
        )

    def _volumes(self, layout: WorkspaceLayout) -> tuple[Volume, ...]:
        pvc = self._settings.sandbox_pvc
        data = Volume("data", pvc, layout.user_prefix, DATA_MOUNT)
        if layout.space is None:
            return (data,)
        return (data, Volume("space", pvc, layout.space, SPACE_MOUNT))

    async def attach(self, ref: SandboxRef, req: PodRequest, *, created: bool) -> None:
        if req.credentials is None or not req.credential_proxy:
            return
        try:
            await self._egress.bind(ref.sandbox_uuid, list(req.credentials.egress))
        except CredentialProxyOff:
            logger.warning(
                "会话 Pod %s 建的时候没开凭据代理，这一轮的令牌注入不了", ref.sandbox_uuid
            )

    async def ready(self, ref: SandboxRef) -> None:
        deadline = time.monotonic() + self._settings.cli_ready_timeout_s
        while not await self._exec.ping(ref.sandbox_uuid):
            if time.monotonic() > deadline:
                raise TimeoutError(f"会话 Pod {ref.sandbox_uuid} 的 execd 没有就绪")
            await asyncio.sleep(0.5)


@dataclass(frozen=True)
class _Probe:
    present: bool
    session: str | None = None
    ready: bool = False


class BridgeLauncher:
    CHECK_EVERY_S = 5.0

    def __init__(
        self,
        settings: Settings,
        runtime: SandboxRuntime,
        exec: SandboxExec,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._runtime = runtime
        self._exec = exec
        self._transport = transport

    def port(self, slot: int) -> int:
        return self._settings.cli_bridge_port + slot

    async def ensure(self, ref: SandboxRef, slot: int, req: PodRequest) -> PodEndpoint:
        session = str(req.thread_uuid)
        if req.credentials is not None:
            await self._exec.put_home_secrets(
                ref.sandbox_uuid, req.credentials.home, files_home=LOCAL_HOME
            )
            await self._exec.put_env(ref.sandbox_uuid, req.credentials.env)
        ep = await self._runtime.endpoint(ref.sandbox_uuid, self.port(slot))
        token = await self._runtime.service_token(ref.sandbox_uuid)
        if token is None:
            raise RuntimeError(f"会话 Pod {ref.sandbox_uuid} 没有 bridge 服务令牌")
        probe = await self._probe(ep.url)
        if probe.present and probe.session != session:
            logger.warning(
                "会话 Pod %s 的端口 %d 上是会话 %s 的 bridge，先停掉",
                ref.sandbox_uuid,
                self.port(slot),
                probe.session,
            )
            if probe.session:
                await self.stop(ref, probe.session)
            await self._await_free(ep.url)
            probe = _Probe(present=False)
        cmd_id = None if probe.present else await self._launch(ref, slot, req)
        if not probe.ready:
            await self._await_ready(ref, ep.url, session, cmd_id)
        return PodEndpoint("ws://" + ep.url.removeprefix("http://"), token.get_secret_value())

    async def stop(self, ref: SandboxRef, session: str) -> None:
        pid = f"{BRIDGE_DIR}/{session}.pid"
        command = f'[ -f {pid} ] && kill -TERM "$(cat {pid})" 2>/dev/null; rm -f {pid}; true'
        try:
            await self._exec.spawn(ref.sandbox_uuid, CommandSpec(command, cwd="/tmp"))
        except Exception:
            logger.warning("停会话 %s 的 bridge 失败", session, exc_info=True)

    async def _launch(self, ref: SandboxRef, slot: int, req: PodRequest) -> str:
        script, env = self._command(slot, req)
        logger.info("在会话 Pod %s 里拉起会话 %s 的 bridge", ref.sandbox_uuid, req.thread_uuid)
        return await self._exec.spawn(ref.sandbox_uuid, CommandSpec(script, cwd="/tmp", env=env))

    def _command(self, slot: int, req: PodRequest) -> tuple[str, dict[str, str]]:
        cli, model, layout = req.cli, req.model, req.layout
        session = str(req.thread_uuid)
        agent_env: dict[str, str] = {}
        adapter = cli_adapter(cli.cli_type)
        allow = [*_AGENT_ENV_BASE, adapter.config_dir_env]
        if model is not None:
            agent_env |= adapter.model_env(model)
            allow.append(adapter.model_key_env)
        trust = MitmTrust() if req.credential_proxy else None
        agent_env.update(_git_env(trust))
        if trust is not None:
            allow.extend(trust.inherited)
        if req.credentials is not None:
            allow.extend(req.credentials.env.names())
        agent_env.update(req.agent_env)
        allow.extend(agent_env)
        token_file = f"{BRIDGE_DIR}/{session}.token"
        env = {
            "ATLAS_BRIDGE_TOKEN_FILE": token_file,
            "ATLAS_BRIDGE_SESSION_ID": session,
            "ATLAS_BRIDGE_LISTEN_PORT": str(self.port(slot)),
            "ATLAS_BRIDGE_AGENT_CMD": cli.adapter,
            "ATLAS_BRIDGE_WORKSPACE": layout.workdir,
            "ATLAS_BRIDGE_AGENT_ENV_ALLOW": ",".join(dict.fromkeys(allow)),
            "HOME": LOCAL_HOME,
            adapter.config_dir_env: layout.real(HOME_CLAUDE),
            **agent_env,
        }
        q = shlex.quote
        script = (
            f'mkdir -p "$ATLAS_BRIDGE_WORKSPACE" "${adapter.config_dir_env}" '
            f"{LOCAL_HOME} {BRIDGE_DIR} || exit 1; "
            f'umask 077; printf %s "${SERVICE_TOKEN_ENV}" > {q(token_file)}; umask 022; '
        )
        unset = f"-u {SERVICE_TOKEN_ENV}"
        if model is not None:
            env[MODEL_KEY_ENV] = model.key
            key = adapter.model_key_env
            script += f'{key}="${MODEL_KEY_ENV}"; export {key}; '
            unset += f" -u {MODEL_KEY_ENV}"
        log = q(f"{BRIDGE_DIR}/{session}.log")
        script += (
            f"echo $$ > {q(f'{BRIDGE_DIR}/{session}.pid')}; "
            f"exec env {unset} python -m atlas_bridge >> {log} 2>&1"
        )
        return script, env

    async def _probe(self, url: str) -> _Probe:
        try:
            async with self._client() as client:
                resp = await client.get(f"{url}/readyz")
        except httpx.TransportError:
            return _Probe(present=False)
        return _Probe(
            present=True, session=resp.headers.get(HEADER_SESSION), ready=resp.status_code == 200
        )

    async def _await_free(self, url: str) -> None:
        deadline = time.monotonic() + self._settings.cli_ready_timeout_s
        while (await self._probe(url)).present:
            if time.monotonic() > deadline:
                raise SandboxUnavailableError("会话 Pod 里旧的 bridge 一直没有退出")
            await asyncio.sleep(0.5)

    async def _await_ready(
        self, ref: SandboxRef, url: str, session: str, cmd_id: str | None
    ) -> None:
        deadline = time.monotonic() + self._settings.cli_ready_timeout_s
        next_check = time.monotonic() + self.CHECK_EVERY_S
        while True:
            probe = await self._probe(url)
            if probe.ready and probe.session == session:
                return
            now = time.monotonic()
            if now > deadline:
                raise TimeoutError(f"会话 {session} 的 bridge 在时限内没有就绪")
            if cmd_id is not None and now >= next_check:
                next_check = now + self.CHECK_EVERY_S
                try:
                    status = await self._exec.status(ref.sandbox_uuid, cmd_id)
                except CommandGone:
                    status = None
                if status is None or not status.running:
                    raise RuntimeError(
                        f"会话 {session} 的 bridge 启动失败（bridge 或 CLI 退出，"
                        f"日志在 Pod 的 {BRIDGE_DIR}/{session}.log）"
                    )
            await asyncio.sleep(0.5)

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=5.0, transport=self._transport, trust_env=False)


OpenRunQuery = Callable[[Sequence[UUID]], Awaitable[dict[UUID, tuple[bool, datetime | None]]]]


class PodIdleReaper:
    def __init__(
        self,
        provisioning: SandboxProvisioning,
        runs: OpenRunQuery | None,
        release: Callable[[BizRef], Awaitable[None]],
        settings: Settings,
    ) -> None:
        self._prov = provisioning
        self._runs = runs
        self._release = release
        self._settings = settings

    async def reap(self) -> int:
        if self._runs is None:
            return 0
        horizon = datetime.now(UTC) - timedelta(seconds=self._settings.cli_pod_idle_ttl_s)
        released = 0
        serving = [biz for biz, _ in await self._prov.serving(BizType.CLI_AGENT)]
        runs = await self._runs([biz.biz_id for biz in serving])
        for biz in serving:  # 逐个：要停掉会话 Pod 里的 bridge，各在各的沙箱
            open_run, last_ended = runs.get(biz.biz_id, (False, None))
            if open_run or (last_ended is not None and last_ended > horizon):
                continue
            logger.info("会话 %s 闲置，停掉它的 bridge、释放", biz.biz_id)
            await self._release(biz)
            released += 1
        return released


class SessionPods:
    def __init__(
        self,
        provisioning: SandboxProvisioning,
        bridges: BridgeLauncher,
        settings: Settings,
        *,
        runs: OpenRunQuery | None = None,
    ) -> None:
        self._prov = provisioning
        self._bridges = bridges
        self._settings = settings
        self.reaper = PodIdleReaper(provisioning, runs, self._release_idle, settings)

    async def ensure(
        self,
        thread: Thread,
        cli: CliSpec,
        *,
        model: CliModel | None = None,
        credentials: TurnCredentials | None = None,
        browser: bool = False,
        agent_env: Mapping[str, str] | None = None,
    ) -> PodEndpoint:
        req = PodRequest(
            thread_uuid=thread.thread_uuid,
            workspace_dir=thread.workspace_dir,
            user_uuid=thread.owner_uuid,
            cli=cli if cli.image else replace(cli, image=self._settings.cli_default_image),
            model=model,
            credentials=credentials,
            browser=browser,
            agent_env=dict(agent_env or {}),
            space=thread.space_prefix,
            tree=thread.sandbox_thread_id if thread.owned_by_agent else None,
        )
        biz = _biz(thread.thread_uuid, thread.owner_uuid, agent=thread.owned_by_agent)
        ref = await self._prov.ensure(biz, req)
        slot = await self._prov.slot(biz)
        if slot is None:
            raise SandboxUnavailableError(f"会话 {thread.thread_uuid} 刚分到的会话 Pod 已被退役")
        return await self._bridges.ensure(ref, slot, req)

    async def release(self, thread_uuid: UUID, user_uuid: UUID) -> None:
        await self._release(_biz(thread_uuid, user_uuid), reason="release")

    async def reap_orphans(self, live_threads: Iterable[UUID]) -> int:
        live = set(live_threads)
        orphans = [biz for biz, _ in await self._prov.serving(BizType.CLI_AGENT)]
        for biz in orphans:  # 逐个：停 bridge，各在各的沙箱
            if biz.biz_id not in live:
                await self._stop(biz)
        return await self._prov.reap_orphans(BizType.CLI_AGENT, live)

    async def _release_idle(self, biz: BizRef) -> None:
        await self._release(biz, reason="idle")

    async def _release(self, biz: BizRef, *, reason: DestroyReason) -> None:
        await self._stop(biz)
        await self._prov.release(biz, reason=reason)

    async def _stop(self, biz: BizRef) -> None:
        ref = await self._prov.current(biz)
        if ref is not None:
            await self._bridges.stop(ref, str(biz.biz_id))


def _biz(thread_uuid: UUID, user_uuid: UUID, *, agent: bool = False) -> BizRef:
    subject = Subject.AGENT if agent else Subject.PERSON
    return BizRef(BizType.CLI_AGENT, thread_uuid, user_uuid, subject)
