from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts.spec import SandboxProfile, SandboxSpec

from ...domain.workspace_layout import DATA_MOUNT, SPACE_MOUNT, WorkspaceLayout
from ..base.execution.ports import SandboxExec
from ..base.execution.values import ENV_FILE
from ..base.lifecycle.spec import CreateSpec, Labels, Resources, Volume
from ..base.network.policy import NetworkPolicy
from ..provisioning.model import BizRef, BizType, SandboxRef, Sharing, Subject
from ..provisioning.service import SandboxProvisioning

if TYPE_CHECKING:
    from ...settings import Settings

__all__ = [
    "BENCH_TEMPLATE",
    "STRICT_TEMPLATE",
    "ImageDenied",
    "ImagePolicy",
    "NativeRequest",
    "NativeSandboxKind",
    "NativeSandboxService",
    "WorkspaceRef",
    "credential_proxy",
]

logger = logging.getLogger(__name__)

STRICT_TEMPLATE = "sbx-strict"
BENCH_TEMPLATE = "bench"
_TEMPLATES: dict[str, SandboxProfile] = {STRICT_TEMPLATE: "strict", BENCH_TEMPLATE: "bench"}


def template_of(profile: SandboxProfile) -> str:
    return BENCH_TEMPLATE if profile == "bench" else STRICT_TEMPLATE


class ImageDenied(PermissionError):
    pass


@dataclass(frozen=True)
class WorkspaceRef:
    root_thread_uuid: UUID
    user_uuid: UUID
    workspace_dir: str = field(default="", compare=False)
    space: str | None = field(default=None, compare=False)
    exclusive: bool = field(default=False, compare=False)

    def biz(self) -> BizRef:
        subject = Subject.AGENT if self.exclusive else Subject.PERSON
        return BizRef(BizType.NATIVE, self.root_thread_uuid, self.user_uuid, subject)

    def layout(self) -> WorkspaceLayout:
        return WorkspaceLayout.of(
            self.user_uuid, self.root_thread_uuid, self.workspace_dir, space=self.space
        )

    @classmethod
    def of_thread(cls, thread: Any) -> WorkspaceRef:
        return cls(
            thread.sandbox_thread_id,
            thread.owner_uuid,
            thread.workspace_dir,
            space=thread.space_prefix,
            exclusive=thread.owned_by_agent,
        )


@dataclass(frozen=True)
class NativeRequest:
    spec: SandboxSpec
    ws: WorkspaceRef

    @property
    def browser(self) -> bool:
        return self.spec.browser


AllowList = dict[str, list[str]]


class ImagePolicy:
    def __init__(
        self,
        default_image: str,
        allow: AllowList | Callable[[], Awaitable[AllowList]],
        *,
        bench_available: bool,
    ) -> None:
        self._default = default_image
        self._allow = allow
        self._bench = bench_available

    def resolve(self, image: str) -> str:
        return image or self._default

    async def check(self, image: str, profile: SandboxProfile) -> None:
        if profile == "bench" and not self._bench:
            raise ImageDenied("这个部署没有评测档沙箱（未配置 OPENSANDBOX_BENCH_URL）")
        if image == self._default:
            return
        allow = self._allow if isinstance(self._allow, dict) else await self._allow()
        if not any(image.startswith(p) for p in allow.get(profile, [])):
            scope = "评测档的" if profile == "bench" else ""
            raise ImageDenied(f"沙箱镜像 {image!r} 不在{scope}允许范围内")


def credential_proxy(req: NativeRequest | SandboxSpec) -> bool:
    spec = req.spec if isinstance(req, NativeRequest) else req
    return spec.profile != "bench" and not spec.browser


class NativeSandboxKind:
    biz_type = BizType.NATIVE

    def __init__(self, settings: Settings, exec: SandboxExec, images: ImagePolicy) -> None:
        self._settings = settings
        self._exec = exec
        self._images = images

    async def admit(self, req: NativeRequest) -> None:
        await self._images.check(self._images.resolve(req.spec.image), req.spec.profile)

    def share(self, req: NativeRequest) -> Sharing | None:
        if req.spec.profile == "bench" or req.ws.exclusive:
            return None
        return Sharing("browser") if req.browser else Sharing("cred-proxy")

    def build(self, req: NativeRequest, biz: BizRef) -> CreateSpec:
        s = self._settings
        layout = req.ws.layout()
        volumes = [Volume("data", s.sandbox_pvc, layout.user_prefix, DATA_MOUNT)]
        if layout.space is not None:
            volumes.append(Volume("space", s.sandbox_pvc, layout.space, SPACE_MOUNT))
        env = {
            "EXECD_INIT": "1",
            "EXECD_ENVS": ENV_FILE,
            "TMPDIR": "/tmp",
        }
        network = NetworkPolicy.allow_all()
        if req.spec.profile != "bench":
            env["HOME"] = "/home/agent"
            if credential_proxy(req):
                network = network.with_credentials()
                trust = network.trust()
                assert trust is not None
                env |= trust.env()
        elif proxy := s.sandbox_bench_proxy.get_secret_value():
            for name in ("http_proxy", "https_proxy"):
                env[name] = env[name.upper()] = proxy
            env["no_proxy"] = env["NO_PROXY"] = "localhost,127.0.0.1,::1,.svc,.cluster.local"
        return CreateSpec(
            template=template_of(req.spec.profile),
            image=self._images.resolve(req.spec.image),
            entrypoint=("tail", "-f", "/dev/null"),
            network=network,
            resources=Resources(
                s.sandbox_cpu_request,
                s.sandbox_cpu_limit,
                s.sandbox_memory_request,
                s.sandbox_memory_limit,
                s.sandbox_ephemeral_storage_limit,
            ),
            env=env,
            volumes=tuple(volumes),
            labels=Labels.of(user=str(biz.user_uuid)),
        )

    async def attach(self, ref: SandboxRef, req: SandboxSpec, *, created: bool) -> None:
        return None

    async def ready(self, ref: SandboxRef) -> None:
        deadline = time.monotonic() + self._settings.opensandbox_timeout_s
        while not await self._exec.ping(ref.sandbox_uuid):
            if time.monotonic() > deadline:
                raise TimeoutError(f"沙箱 {ref.sandbox_uuid} 的 execd 没有就绪")
            await asyncio.sleep(0.5)


class IdleReaper:
    def __init__(
        self,
        provisioning: SandboxProvisioning,
        exec: SandboxExec,
        idle_ttl_s: float | Callable[[], float],
    ) -> None:
        self._prov = provisioning
        self._exec = exec
        self._idle_ttl = idle_ttl_s if callable(idle_ttl_s) else (lambda: idle_ttl_s)

    async def reap(self) -> int:
        now = datetime.now(UTC)
        released = 0
        # 逐个：各个沙箱各自的 execd，问完马上决定要不要释放
        for biz, ref in await self._prov.serving(BizType.NATIVE):
            try:
                activity = await self._exec.activity(ref.sandbox_uuid)
            except Exception:
                logger.warning("查沙箱 %s 的活动失败，这次不回收", ref.sandbox_uuid, exc_info=True)
                continue
            if activity.busy() or activity.idle_for(now) < self._idle_ttl():
                continue
            logger.info("工作区 %s 的沙箱 %s 闲置，释放", biz.biz_id, ref.sandbox_uuid)
            await self._prov.release(biz, reason="idle")
            released += 1
        return released


class NativeSandboxService:
    def __init__(
        self,
        provisioning: SandboxProvisioning,
        exec: SandboxExec,
        *,
        idle_ttl_s: float | Callable[[], float],
    ) -> None:
        self._prov = provisioning
        self.reaper = IdleReaper(provisioning, exec, idle_ttl_s)

    async def ensure(self, ws: WorkspaceRef, spec: SandboxSpec) -> SandboxRef:
        return await self._prov.ensure(ws.biz(), NativeRequest(spec, ws))

    async def current(self, ws: WorkspaceRef) -> SandboxRef | None:
        return await self._prov.current(ws.biz())

    async def current_of_user(self, ws: WorkspaceRef) -> SandboxRef | None:
        return await self._prov.current_of_user(ws.biz())

    async def confirm_gone(self, ws: WorkspaceRef, ref: SandboxRef) -> bool:
        return await self._prov.confirm_gone(ws.biz(), ref)

    async def profile_of(self, ref: SandboxRef) -> SandboxProfile | None:
        described = await self._prov.describe(ref)
        if described is None:
            return None
        return _TEMPLATES.get(described.template_code, "strict")

    async def release(self, ws: WorkspaceRef) -> None:
        await self._prov.release(ws.biz(), reason="release")

    async def reap_orphans(self, live_ws: Iterable[UUID]) -> int:
        return await self._prov.reap_orphans(BizType.NATIVE, live_ws)
