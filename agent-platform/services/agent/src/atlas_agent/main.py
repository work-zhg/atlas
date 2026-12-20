from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from atlas_appconfig import LiveParams, preload
from atlas_engine.contracts import SYSTEM_BUSY, EngineError
from atlas_jobs import JobScheduler
from atlas_tenancy import TenantScope
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import exc as sa_exc
from starlette.requests import Request

from .api.internal import router as internal_router
from .api.v1 import router as v1_router
from .api.v1.previews import install_log_mask
from .api.v1.tenant_settings import tenant_config_router
from .auth.service import listen_invalidations
from .auth.uc import UCClient
from .browser.component import BrowserComponent
from .capacity import CapacityService
from .cli.runtime import CliRuntime
from .config import get_settings
from .db.session import get_sessionmaker
from .device.gateway import DeviceGateway, GatewayUnavailable
from .device.sessions import DeviceSessions
from .errors import AppError, CapabilityUnavailable
from .executor.compose import build_executor, register_jobs
from .instance import instance_id
from .maintainer import Maintainer
from .memory import Backfiller, make_memory_runtime
from .ops import mount_ops
from .ops.setup import SetupStore
from .outbound import IdentityScopeMiddleware
from .redisx import get_redis_component, make_redis, shared_redis
from .runtime_config import RuntimeConfig
from .sandbox.base.lifecycle.templates import template_publisher
from .sandbox.component import SandboxComponent
from .stream.gate import StreamGate, StreamsBusy
from .telemetry import setup_telemetry, shutdown_telemetry

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _on_sigterm(start_drain: Callable[[], None]) -> None:
    """收到 SIGTERM 就开始停机交接（横向扩展设计 §6），再交给 uvicorn 原来的处理。

    ★ 为什么不能等 lifespan 的 shutdown：uvicorn 收到信号后先停止接新连接，然后
      **一直等进行中的响应结束**才走 lifespan shutdown —— 而会话 SSE 永不自己结束。
      不在信号到达的那一刻就开始交接、关 SSE，进程只会被 K8s 强杀，run 走最慢的
      租约过期接管。
    ★ 只在主线程装得上（signal 的限制）：测试里 lifespan 跑在别的线程，跳过即可。
    """
    loop = asyncio.get_running_loop()
    previous = signal.getsignal(signal.SIGTERM)

    def handler(signum: int, frame: object) -> None:
        loop.call_soon_threadsafe(start_drain)
        if callable(previous):
            previous(signum, frame)

    with contextlib.suppress(ValueError):
        signal.signal(signal.SIGTERM, handler)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """★ 后台任务从「没有租户」开始：它们处理哪个租户的数据，就自己进入哪个租户（atlas_tenancy）。

    测试里 lifespan 可能跑在带着测试租户的任务里，不清掉的话后台任务会继承它，漏设租户的
    后台路径就测不出来。
    """
    with TenantScope.isolated():
        async with _lifespan(app):
            yield


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """执行器、维护者与各后台任务的生命周期（横向扩展设计 §3 · §6 · §7）。

    ★ 启动时不再做「本进程专属」的回收：在途 run 由各实例的兜底任务按租约接管，
      孤儿 Pod 由维护者（全局一个）定期回收 —— 多副本下每个副本启动各跑一遍
      reap 会与别的副本正在建的 Pod 竞态。
    """
    settings = get_settings()
    executes = settings.server_role != "api"
    logger.info("atlas-server 启动：角色=%s 实例=%s", settings.server_role, instance_id())
    # ★ 遥测要在任何 span 产生之前装好。装不上不拦着进程起（它是旁路），
    #   但会把失败喊出来 —— 否则就成了「以为在采集其实没有」。
    setup_telemetry(settings)
    # 运行期配置（支线 C）：把 Atlas 声明的 key 登记到库里。★ 类型和库里的对不上直接启动失败 ——
    #   要改类型就换 key 名（滚动发布时新旧两版同时读同一行）
    await app.state.runtime_config.config.register()
    # 系统参数（config.py 的 param 字段）：读一次库里的值，之后每隔几秒看一眼有没有改过
    live_params = LiveParams(settings, app.state.runtime_config.config)
    await live_params.start()
    # CLI 智能体的执行环境：沙箱组件的会话 Pod（c4-model/agent/sandbox/
    # code-sandbox-session-pod.html），由 OpenSandbox 的 opensandbox-cli 建。
    # 建沙箱的效率锁在 Redis：用进程级的共享连接（redisx.RedisComponent）
    pods_sandbox = SandboxComponent.build(settings, shared_redis())
    # 浏览器的附加件：开了浏览器的 CLI 智能体，会话 Pod 建好时导入登录态、拉起守护
    BrowserComponent.attach(settings, pods_sandbox)
    pods = pods_sandbox.pods
    # 跨会话记忆（doc/memory-design.html）。★ 没接入记忆服务就是 None —— 执行器、管理接口、
    #   补记据此完全跳过，不回落任何假实现。
    memory = make_memory_runtime(settings, get_sessionmaker())
    app.state.memory = memory
    # 沙箱模板的发布（改造计划 B2）：只在集群里才有 ServiceAccount；不在集群里（本机 make serve）
    #   模板照样能查、能修订，发布时报「没有配置」
    app.state.template_publisher = template_publisher(settings)
    # 本机 CLI（agent-platform/doc/design/device-cli-design.html）：经设备网关连到使用者电脑上的
    # bridge。没部署设备网关时为 None，本机 CLI 智能体的一轮明确报错
    devices = (
        DeviceSessions(get_sessionmaker(), DeviceGateway(settings))
        if settings.device_gateway_url
        else None
    )
    app.state.executor = build_executor(
        get_sessionmaker(),
        settings,
        # CLI 智能体的执行：经会话 Pod（或使用者电脑）上的 bridge（上游协议 atlas.host.v1）
        cli_runtime=CliRuntime(get_sessionmaker(), settings, pods, devices=devices),
        memory=memory,
    )

    executor = app.state.executor
    # 兜底与续租是定时任务库的实例任务（design-run-dispatch.html）：满了没接的、发版交出来的、
    # 崩溃后租约过期的、续跑信号丢了的 run 都由兜底任务接走。★ 停机时先交接、再停它 ——
    # 交接期间在跑的 run 还要续租
    jobs: JobScheduler = app.state.jobs
    register_jobs(jobs, executor, settings)
    jobs.start()

    # ★ 停机交接：信号到达即开始（见 _on_sigterm），lifespan 的 shutdown 只是等它做完
    gate: StreamGate = app.state.stream_gate

    def start_drain() -> None:
        if getattr(app.state, "draining", False):
            return
        app.state.draining = True
        logger.info("收到停机信号：关准入、关闭事件流、交接在跑的 run")
        gate.drain()
        app.state.drain_task = asyncio.create_task(executor.drain(), name="drain")

    app.state.draining = False
    _on_sigterm(start_drain)

    background: list[asyncio.Task[None]] = [
        # 授权快照失效广播（§7.3）：别的实例撤销了用户，本实例清缓存
        asyncio.create_task(listen_invalidations(settings), name="authz-invalidations"),
    ]
    maintainer = None
    if executes:
        # 全局单例任务（Pod 回收、会话后补记）：所有执行器竞选，一个在做（§7.1）
        maintainer = Maintainer(
            settings,
            get_sessionmaker(),
            backfiller=(
                Backfiller(
                    memory,
                    executor.model_builder,
                    lambda: make_redis(settings),
                )
                if memory is not None
                else None
            ),
            setup_secrets=SetupStore(
                app.state.runtime_config.config, app.state.runtime_config.keys
            ).rewrap_secrets,
        )
        background.append(asyncio.create_task(maintainer.run_forever(), name="maintainer"))

    try:
        yield
    finally:
        await live_params.stop()
        start_drain()  # 没收到 SIGTERM 的停机（本机 Ctrl-C、测试）也走交接
        await executor.shutdown()
        await jobs.stop()
        for task in background:
            task.cancel()
        for task in background:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        if maintainer is not None:
            await maintainer.stop()
            await maintainer.release()
        await app.state.uc.aclose()
        # Redis 的共享连接池最后关：上面的交接、让位都还要用它
        with contextlib.suppress(Exception):
            await get_redis_component().aclose()
        get_redis_component.cache_clear()
        # ★ executor 停完再 flush：最后那批 span 往往正是收尾阶段产生的，
        #   顺序反过来就会把它们丢在缓冲里。
        shutdown_telemetry()


def create_app() -> FastAPI:
    # ★ 先读一次系统参数：下面建的用户中心客户端、SSE 闸门要用上库里的值（重启生效的那些）
    preload(get_settings(), get_settings().database_url)
    app = FastAPI(title="Atlas", version="0.1.0", lifespan=lifespan)
    # 用户中心客户端（权限设计 §4）：每个请求按 X-Auth-Uid 取授权快照；内网免令牌，不需要应用凭据。
    # ★ 建在这里而不是 lifespan：app 一建出来鉴权就可用（lifespan 结束时关闭）
    app.state.uc = UCClient(get_settings())

    # web 前端跨源直连（含 SSE）。allow_headers 必须显式列出自定义头 ——
    # 尤其 Last-Event-ID：断线续传靠它，漏了会静默退化成"每次重连都从头拉"。
    settings = get_settings()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        # Range：文件预览按前 1 MiB 取文本（doc/detail/file-preview.html §08）
        allow_headers=[
            "Content-Type",
            "X-Uid",
            "Idempotency-Key",
            "Last-Event-ID",
            "Range",
        ],
    )
    # 每个请求一个干净的出站身份（主体解析时设置，见 outbound.py）
    app.add_middleware(IdentityScopeMiddleware)
    install_log_mask()

    app.include_router(v1_router)
    # 集群内接口（设备网关核对设备令牌）。API 网关挡掉 /internal/
    app.include_router(internal_router)
    # 运行期配置（应用配置库）：租户设置的管理接口给租户管理员（settings:manage），系统参数的
    # 只给运营中心（运营接口）；lifespan 里登记 key
    app.state.runtime_config = RuntimeConfig(settings, get_sessionmaker())
    app.state.capacity = CapacityService(app.state.runtime_config)
    app.include_router(tenant_config_router(app.state.runtime_config.config))
    # 定时任务（兜底、续租）：lifespan 里注册任务并启动；只读的管理接口在运营接口里
    app.state.jobs = JobScheduler()
    # 运营接口（/ops/v1）：租户的创建、删除，份额，沙箱模板，系统参数，系统任务。
    # ★ 没有停用、恢复：Atlas 不知道租户状态，停用后用户中心对这个租户的人回答无权限
    mount_ops(app, settings)

    # ★ SSE 并发闸门。会话流的寿命是「用户开着这个会话多久」，而不是「一轮
    #   多久」—— 每条占一个 Redis 连接，不设限的表现是**所有** HTTP 请求一起
    #   变慢（池耗尽后新命令排队）。见 stream/gate.py。
    #
    #   放在 create_app 而不是 lifespan：它是进程级资源计数器，测试里直接
    #   construct app 也要能用。
    app.state.stream_gate = StreamGate(settings.sse_max_connections)

    @app.exception_handler(StreamsBusy)
    async def streams_busy_handler(_: Request, exc: StreamsBusy) -> JSONResponse:
        """503 + Retry-After。★ 明确拒绝，不排队等一个可能几小时才释放的槽位。"""
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "5"},
            content={"error": {"kind": "streams_busy", "message": str(exc), "details": {}}},
        )

    @app.exception_handler(sa_exc.TimeoutError)
    async def db_pool_busy_handler(_: Request, exc: sa_exc.TimeoutError) -> JSONResponse:
        """数据库连接池占满、等不到连接：503 + Retry-After（可重试），不是 500。"""
        logger.warning("数据库连接池占满：%s", exc)
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "2"},
            content={
                "error": {"kind": "db_busy", "message": "系统忙不过来了，请稍后重试", "details": {}}
            },
        )

    @app.exception_handler(EngineError)
    async def engine_error_handler(_: Request, exc: EngineError) -> JSONResponse:
        """统一错误体（文档 §11）：{"error": {kind, message, details}}。

        engine 的 InvalidSpec 在这里变成 400 —— 编辑器点保存时就能看到
        "opus-5 不接受 temperature"，而不是等到某次 run 才炸（§3 D3）。
        """
        status = 503 if exc.retryable else 400
        return JSONResponse(
            status_code=status,
            content={
                "error": {
                    "kind": exc.kind,
                    "message": exc.message,
                    "details": {k: str(v) for k, v in exc.details.items()},
                }
            },
        )

    @app.exception_handler(CapabilityUnavailable)
    async def capability_handler(request: Request, exc: CapabilityUnavailable) -> JSONResponse:
        """请求里用到的依赖服务连不上（模型平台、MCP 网关、知识库……）：503 可重试，一行日志。

        ★ 原先落到 500，每次都打一屏堆栈：运营中心重试开通初始化时，日志里大半是它刷的
          （多人验证 2026-12-14「顺带看到的」）。
        ★ 不是依赖故障的（system_fault 为假，配置、授权一类）照旧 500 并记堆栈：这里只收依赖故障。
        """
        if not exc.system_fault:
            logger.error("%s %s 失败", request.method, request.url.path, exc_info=exc)
            return JSONResponse(
                status_code=500,
                content={"error": {"kind": exc.kind, "message": SYSTEM_BUSY, "details": {}}},
            )
        logger.warning("%s %s：依赖的服务不可用：%s", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "5"},
            content={"error": {"kind": exc.kind, "message": exc.user_message, "details": {}}},
        )

    @app.exception_handler(GatewayUnavailable)
    async def device_gateway_handler(_: Request, exc: GatewayUnavailable) -> JSONResponse:
        """设备网关连不上：用户处理不了，原文只进日志。"""
        logger.warning("设备网关不可用：%s", exc)
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "kind": "device_gateway_unavailable",
                    "message": "设备网关暂时不可用，稍后再试",
                    "details": {},
                }
            },
        )

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "kind": exc.kind,
                    "message": exc.message,
                    "details": {k: str(v) for k, v in exc.details.items()},
                }
            },
        )

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    async def readyz(request: Request) -> JSONResponse:
        """就绪探针：停机交接期间返回 503，负载均衡摘掉本实例（横向扩展设计 §6）。"""
        if getattr(request.app.state, "draining", False):
            return JSONResponse(status_code=503, content={"status": "draining"})
        return JSONResponse(content={"status": "ok"})

    return app


app = create_app()
