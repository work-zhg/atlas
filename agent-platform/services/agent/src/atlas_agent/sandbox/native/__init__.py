"""沙箱 · 原生沙箱（c4-model/agent/sandbox/code-sandbox-native.html）：原生智能体的 Shell 沙箱。

按工作区要沙箱（子智能体和父会话共用一个）；换算成通用供给的业务：类型 NATIVE、业务 id 是根会话的
uuid、人是会话的文件主体。沙箱归主体，由通用供给管理；strict 和评测两档各对应一个模板。

    WorkspaceRef          一个工作区：根会话 + 文件主体（+ 应用工作空间、是不是一个会话一个沙箱）
    NativeRequest         一次确保：沙箱规格 + 工作区
    ImagePolicy           镜像准入：空镜像换成默认，按档位只放行各自的前缀
    NativeSandboxKind     原生沙箱这一种（SandboxKind）：档位选模板、把主体的整个前缀挂到 /data
                          （用应用工作空间的再挂 /space）、strict 档按（模板，镜像）共享、评测档和
                          以数字员工为权限的会话独占，就绪看 execd /ping
    NativeSandboxService  ensure · current · current_of_user · confirm_gone · profile_of ·
                          reap_idle · release · reap_orphans

★ 一个人一个沙箱（同模板、同镜像）：这个人的工作区都绑在它上面，每条命令带自己工作区的 cwd。
  会话之间不隔离（Shell 能读写别的会话的文件），这是共享的前提。评测档独占：题目之间不能互相污染。
★ 以数字员工为权限的会话一个会话（连同子孙会话）一个沙箱（sandbox/design-workspace-subject.html
  原理 3）：同一个数字员工同时被很多人用，共用会串进程和登录态；独占才能在建时挂上会话专属的
  /space。
"""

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
    from ...config import Settings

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

#: 档位就是模板：strict（平台默认，开放档：UID 1000、根可写、免密 sudo）、
#: bench（评测：root、根可写）
STRICT_TEMPLATE = "sbx-strict"
BENCH_TEMPLATE = "bench"
_TEMPLATES: dict[str, SandboxProfile] = {STRICT_TEMPLATE: "strict", BENCH_TEMPLATE: "bench"}


def template_of(profile: SandboxProfile) -> str:
    return BENCH_TEMPLATE if profile == "bench" else STRICT_TEMPLATE


class ImageDenied(PermissionError):
    pass


@dataclass(frozen=True)
class WorkspaceRef:
    """一个工作区：所属的根会话加上文件主体（thread.owner_uuid，和对象存储路径 {主体}/… 里的是同一个
    值；以人为权限是会话的创建人）。

    workspace_dir：会话的工作目录（相对 files/），命令默认的 cwd。不参与沙箱绑定（绑定按根会话），
    只按绑定找沙箱时可以不给。space：用的应用工作空间的前缀（挂到 /space，cwd 在那里）。
    exclusive：一个会话一个沙箱（以数字员工为权限），沙箱记在数字员工名下。
    """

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
        """会话的工作区（子会话和根会话是同一个）。thread：会话行（db.models.Thread）。"""
        return cls(
            thread.sandbox_thread_id,
            thread.owner_uuid,
            thread.workspace_dir,
            space=thread.space_prefix,
            exclusive=thread.owned_by_agent,
        )


@dataclass(frozen=True)
class NativeRequest:
    """一次确保沙箱：规格（档位、镜像、带不带浏览器）+ 工作区（挂什么、共不共享）。

    ★ 种类建沙箱时只拿得到请求和业务：挂载要跟着工作区走（/space 是会话专属的），所以一起带上。
    """

    spec: SandboxSpec
    ws: WorkspaceRef

    @property
    def browser(self) -> bool:
        """浏览器的附加件看它决定管不管。"""
        return self.spec.browser


#: 按档位的镜像前缀白名单
AllowList = dict[str, list[str]]


class ImagePolicy:
    """镜像准入。★ 任意镜像 = 任意代码以会话身份跑在集群里；评测档是 root，只该跑评测题的镜像。

    白名单可以是固定的，也可以每次准入时现取（运行期配置 sandbox.image_allow_prefixes，
    runtime_config.py）：管理员改了，下一个新建的沙箱就按新的判。平台默认镜像总是放行。
    """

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
    """这种沙箱建的时候开不开凭据代理（c4-model/agent/credentials/design-credentials.html 原理 5）。

    strict 档一律开：令牌常常是沙箱建好之后才加的，而凭据代理只能在建的时候打开。评测档不下发凭据，
    不开；带浏览器的不开（用户 2026-12-05 定）：开了浏览器的 HTTPS 全被解开再加密，TLS 指纹变了，
    反爬网站更容易拦，这类沙箱里令牌、账号密码不生效。
    """
    spec = req.spec if isinstance(req, NativeRequest) else req
    return spec.profile != "bench" and not spec.browser


class NativeSandboxKind:
    """原生沙箱这一种。无状态：装配时按 biz_type = NATIVE 登记到通用供给，由它在确保沙箱时回调。

    ★ 规格里不能有某个会话特有的东西（会被同一个人的别的会话共用）：挂的是整个 {user}/，cwd 由每条
      命令自己带。

    ★ 出站放行公网，集群网段由平台底线（strict 档 egress 镜像的 deny.always）拒绝；评测档的
      lifecycle server 用不带底线的 egress（它的出网代理在集群内），另给评测代理（集群内地址
      不走代理）。
    ★ strict 档（不带浏览器）一律开凭据代理（见 credential_proxy），并让 git、curl 信任 MITM CA。
    """

    biz_type = BizType.NATIVE

    def __init__(self, settings: Settings, exec: SandboxExec, images: ImagePolicy) -> None:
        self._settings = settings
        self._exec = exec
        self._images = images

    async def admit(self, req: NativeRequest) -> None:
        await self._images.check(self._images.resolve(req.spec.image), req.spec.profile)

    def share(self, req: NativeRequest) -> Sharing | None:
        """strict 档按（模板，镜像）共享，不限个数；评测档、以数字员工为权限的会话独占。

        ★ 带浏览器的另成一组：别的智能体配了和浏览器沙箱一样的镜像，也不能和浏览器沙箱共用 ——
          那样的沙箱可能是它先建的，建好时没拉起浏览器。
        """
        if req.spec.profile == "bench" or req.ws.exclusive:
            return None
        # ★ 开了凭据代理的另成一组：凭据第二版之前建的沙箱没开，不能再共用
        return Sharing("browser") if req.browser else Sharing("cred-proxy")

    def build(self, req: NativeRequest, biz: BizRef) -> CreateSpec:
        s = self._settings
        layout = req.ws.layout()
        volumes = [Volume("data", s.sandbox_pvc, layout.user_prefix, DATA_MOUNT)]
        if layout.space is not None:
            # 应用工作空间：独占的沙箱才有（share 返回 None），会话专属
            volumes.append(Volume("space", s.sandbox_pvc, layout.space, SPACE_MOUNT))
        env = {
            "EXECD_INIT": "1",  # execd 作 PID 1：回收僵尸进程、转发信号
            "EXECD_ENVS": ENV_FILE,  # 默认在 /opt/opensandbox；放 emptyDir，不占容器层
            "TMPDIR": "/tmp",
        }
        network = NetworkPolicy.allow_all()
        if req.spec.profile != "bench":
            # strict 档的 HOME 是模板挂的 emptyDir；评测档按镜像自己的
            # （题目环境可能在 HOME 里预置了东西）
            env["HOME"] = "/home/agent"
            if credential_proxy(req):
                network = network.with_credentials()
                trust = network.trust()
                assert trust is not None
                env |= trust.env()  # git、curl 不认 SSL_CERT_FILE：不另给就过不了 MITM
        elif proxy := s.sandbox_bench_proxy.get_secret_value():
            # curl、uv 认小写，有的工具只认大写：两套都给。集群内地址不走代理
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
            # ★ 整个 {主体}/ 读写挂到 /data。工作区、技能都在它下面，这个人新开的会话一建好目录就
            #   看得见，不用改 Pod
            volumes=tuple(volumes),
            labels=Labels.of(user=str(biz.user_uuid)),
        )

    async def attach(self, ref: SandboxRef, req: SandboxSpec, *, created: bool) -> None:
        return None

    async def ready(self, ref: SandboxRef) -> None:
        """execd 的 /ping 回话才算就绪。

        沙箱报 Running 时 execd 可能还没起来（带 egress 时晚约 1 秒）。
        """
        deadline = time.monotonic() + self._settings.opensandbox_timeout_s
        while not await self._exec.ping(ref.sandbox_uuid):
            if time.monotonic() > deadline:
                raise TimeoutError(f"沙箱 {ref.sandbox_uuid} 的 execd 没有就绪")
            await asyncio.sleep(0.5)


class IdleReaper:
    """原生沙箱的闲置回收：只释放自己的业务，沙箱没有别的业务了才由通用供给退役。"""

    def __init__(
        self,
        provisioning: SandboxProvisioning,
        exec: SandboxExec,
        idle_ttl_s: float | Callable[[], float],
    ) -> None:
        self._prov = provisioning
        self._exec = exec
        # 给函数就每次现读：闲置回收时长是系统参数（sandbox.idle_ttl_s），改了不用重启
        self._idle_ttl = idle_ttl_s if callable(idle_ttl_s) else (lambda: idle_ttl_s)

    async def reap(self) -> int:
        """没有命令在跑、且闲置超过时限：经通用供给释放这个工作区（reason=idle）。

        ★ 命令是不是真的还在跑，由基座执行逐个向 execd 确认；问不到就当它还在跑。
        """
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
    """原生沙箱的入口。闲置回收、删除级联、孤儿回收都只释放自己的业务，沙箱退不退役由通用供给决定。"""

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
        """已有的原样复用：改了镜像或档位，要等闲置回收后才按新配置建。"""
        return await self._prov.ensure(ws.biz(), NativeRequest(spec, ws))

    async def current(self, ws: WorkspaceRef) -> SandboxRef | None:
        """这个工作区绑着、通用供给标为 READY 的沙箱；没有返回 None，不会触发新建。"""
        return await self._prov.current(ws.biz())

    async def current_of_user(self, ws: WorkspaceRef) -> SandboxRef | None:
        """文件读写的选路：工作区自己绑着的，或者这个人的任一个 READY 原生沙箱（它们都把这个人的
        整个前缀挂在 /data）。没有就走对象存储，不会触发新建。"""
        return await self._prov.current_of_user(ws.biz())

    async def confirm_gone(self, ws: WorkspaceRef, ref: SandboxRef) -> bool:
        return await self._prov.confirm_gone(ws.biz(), ref)

    async def profile_of(self, ref: SandboxRef) -> SandboxProfile | None:
        """按通用供给登记的模板 code 换算档位；沙箱已经不在时返回 None。"""
        described = await self._prov.describe(ref)
        if described is None:
            return None
        return _TEMPLATES.get(described.template_code, "strict")

    async def release(self, ws: WorkspaceRef) -> None:
        """会话删除级联（reason=release）。失败只记日志。"""
        await self._prov.release(ws.biz(), reason="release")

    async def reap_orphans(self, live_ws: Iterable[UUID]) -> int:
        """所属会话已不在的工作区，一律释放（reason=orphan）。"""
        return await self._prov.reap_orphans(BizType.NATIVE, live_ws)
