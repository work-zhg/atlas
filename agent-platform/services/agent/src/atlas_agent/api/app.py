from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_servicekit import ServiceParams, watch_jobs
from atlas_tenancy import TenantIsolation, TenantScope
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..auth.uc import UCClient
from ..bots.conversation import BotConversations
from ..bots.jobs import BotConversationsJob, BotInboxCleanupJob
from ..browser.component import BrowserComponent
from ..capacity import CapacityService
from ..cli.runtime import CliRuntime
from ..db.session import get_sessionmaker
from ..descriptions import (
    SWEEP_EVERY_S,
    CompanyCandidates,
    CompanyModel,
    DescriptionJob,
    DescriptionRunner,
)
from ..device.gateway import DeviceGateway
from ..device.sessions import DeviceSessions
from ..executor.compose import build_executor, register_jobs
from ..executor.run_models import GatewayModels
from ..instance import instance_id
from ..maintainer import Maintainer
from ..memory import Backfiller, make_memory_runtime
from ..notifications import NotificationCleanupJob, NotificationJob, NotificationSender
from ..ops import mount_ops
from ..ops.setup import SetupStore
from ..outbound import IdentityScopeMiddleware
from ..params import RuntimeConfig
from ..redisx import get_redis_component, make_redis, shared_notices, shared_redis
from ..reminders import (
    ReminderCleanupJob,
    ReminderDelivery,
    ReminderFinder,
    RemindersJob,
    Viewing,
)
from ..sandbox.base.lifecycle.templates import template_publisher
from ..sandbox.component import SandboxComponent
from ..schedules.conversation import TaskConversations
from ..schedules.due import DueTasks
from ..schedules.following import FireFollower
from ..schedules.jobs import ScheduleCleanupJob, SchedulesJob
from ..schedules.starting import FireStarter
from ..services.service_models import follow_changes as follow_service_models
from ..services.tenant_settings import TenantSettings
from ..settings import Settings, get_settings
from ..stream.gate import StreamGate, affordable_streams
from ..stream.relay import EventRelay
from ..telemetry import setup_telemetry, shutdown_telemetry
from .errors import install_errors
from .internal import router as internal_router
from .v1 import router as v1_router
from .v1.tenant_settings import tenant_config_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    with TenantScope.isolated():
        async with _lifespan(app):
            yield


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    executes = settings.server_role != "api"
    logger.info("atlas-server 启动：角色=%s 实例=%s", settings.server_role, instance_id())
    setup_telemetry(settings)
    await app.state.runtime_config.config.register()
    live_params = ServiceParams(settings, app.state.runtime_config.config)
    await live_params.start()
    pods_sandbox = SandboxComponent.build(settings, shared_redis())
    BrowserComponent.attach(settings, pods_sandbox)
    pods = pods_sandbox.pods
    memory = make_memory_runtime(settings, get_sessionmaker())
    app.state.memory = memory
    app.state.template_publisher = template_publisher(settings)
    devices = (
        DeviceSessions(get_sessionmaker(), DeviceGateway(settings))
        if settings.device_gateway_url
        else None
    )
    models = GatewayModels(settings)
    app.state.executor = build_executor(
        get_sessionmaker(),
        settings,
        model_builder=models,
        cli_runtime=CliRuntime(get_sessionmaker(), settings, pods, devices=devices),
        memory=memory,
    )

    executor = app.state.executor
    notices = shared_notices()
    follow_service_models(notices)
    notices.start()
    jobs: JobScheduler = app.state.jobs
    bots: BotConversationsJob | None = None
    register_jobs(jobs, executor, settings)
    if executes and settings.message_url:
        conversations = BotConversations(
            get_sessionmaker(), settings, app.state.uc, executor, memory
        )
        streams = get_redis_component().event_streams
        bots = BotConversationsJob(get_sessionmaker(), conversations, EventRelay(streams))
        jobs.register(bots, scope="instance", every=1.0)
        jobs.register(BotInboxCleanupJob(get_sessionmaker()), scope="instance", every=3600.0)
        jobs.register(
            RemindersJob(
                get_sessionmaker(),
                ReminderFinder(get_sessionmaker(), settings),
                ReminderDelivery(
                    get_sessionmaker(), settings, app.state.runtime_config, Viewing(shared_redis())
                ),
            ),
            scope="instance",
            every=5.0,
        )
        jobs.register(ReminderCleanupJob(get_sessionmaker()), scope="instance", every=3600.0)
    descriptions = DescriptionRunner(
        get_sessionmaker(),
        CompanyCandidates(settings, shared_redis()),
        CompanyModel(settings, executor.model_builder),
    )
    app.state.descriptions = descriptions
    if executes:
        _register_schedules(app, jobs, settings)
        jobs.register(
            DescriptionJob(descriptions),
            scope="instance",
            every=SWEEP_EVERY_S,
            jitter=SWEEP_EVERY_S / 4,
        )
    jobs.start()
    watch_jobs(jobs)

    gate: StreamGate = app.state.stream_gate

    def hand_over() -> None:
        logger.info("停机：关准入、关闭事件流、交接在跑的 run")
        gate.drain()
        app.state.drain_task = asyncio.create_task(executor.drain(), name="drain")

    background: list[asyncio.Task[None]] = []
    maintainer = None
    if executes:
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

    drain: Drain = app.state.drain
    try:
        async with drain.running(hand_over):
            yield
    finally:
        await live_params.stop()
        await descriptions.aclose()
        await executor.shutdown()
        await jobs.stop()
        if bots is not None:
            await bots.stop()
        for task in background:
            task.cancel()
        for task in background:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        if maintainer is not None:
            await maintainer.stop()
            await maintainer.release()
        await models.aclose()
        await app.state.uc.aclose()
        with contextlib.suppress(Exception):
            await get_redis_component().aclose()
        get_redis_component.cache_clear()
        shutdown_telemetry()


def _register_schedules(app: FastAPI, jobs: JobScheduler, settings: Settings) -> None:
    sessions, state = get_sessionmaker(), app.state
    conversations = TaskConversations(settings, state.uc, state.executor, state.memory)
    jobs.register(
        SchedulesJob(
            DueTasks(sessions), FireStarter(sessions, conversations), FireFollower(sessions)
        ),
        scope="instance",
        every=5.0,
    )
    jobs.register(ScheduleCleanupJob(sessions, settings), scope="instance", every=3600.0)
    sender = NotificationSender(sessions, settings, state.runtime_config)
    jobs.register(NotificationJob(sessions, sender), scope="instance", every=5.0)
    jobs.register(NotificationCleanupJob(sessions, settings), scope="instance", every=3600.0)


def create_app() -> FastAPI:
    app = FastAPI(title="Atlas", version="0.1.0", lifespan=lifespan)
    app.state.uc = UCClient(get_settings())

    settings = get_settings()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "X-Uid",
            "Idempotency-Key",
            "Last-Event-ID",
            "Range",
        ],
    )
    app.add_middleware(IdentityScopeMiddleware)

    app.include_router(v1_router)
    app.include_router(internal_router)
    app.state.runtime_config = RuntimeConfig(settings, get_sessionmaker())
    app.state.capacity = CapacityService(app.state.runtime_config)
    app.state.tenant_settings = TenantSettings(app.state.runtime_config, app.state.capacity)
    app.include_router(tenant_config_router(app.state.runtime_config.config))
    app.state.jobs = JobScheduler(instance=instance_id())
    mount_ops(app, settings)

    app.state.stream_gate = StreamGate(affordable_streams(settings.sse_max_connections))

    app.state.drain = drain = Drain()
    drain.mount(app)
    install_errors(app)
    app.add_middleware(TenantIsolation)
    return app
