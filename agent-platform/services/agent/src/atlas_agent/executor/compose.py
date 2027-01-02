from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_jobs import JobScheduler
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..capacity import CapacityService
from ..instance import instance_id
from ..params import RuntimeConfig
from ..providers.llm.model_builder import ModelBuilder
from ..settings import Settings
from .assembly import CapabilityAssembly
from .continuation import Continuation
from .run_models import GatewayModels
from .runtime import NativeRuntime
from .scheduling import RunWorker
from .segment import RuntimeRegistry, SegmentExecution
from .titling import TitleWriter

if TYPE_CHECKING:
    from ..memory import MemoryRuntime


def build_executor(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    *,
    model_builder: ModelBuilder | None = None,
    cli_runtime: Any = None,
    memory: MemoryRuntime | None = None,
    instance: str | None = None,
) -> RunWorker:
    build_model = model_builder or GatewayModels(settings)
    owner = instance or instance_id()
    worker: RunWorker | None = None

    async def dispatch(run_id: UUID) -> None:
        assert worker is not None, "执行器还没装配完"
        await worker.dispatch(run_id)

    assembly = CapabilityAssembly(
        sessionmaker,
        settings,
        build_model,
        dispatch_run=dispatch,
        memory=memory,
    )
    runtimes = RuntimeRegistry(native=NativeRuntime(assembly), cli=cli_runtime)
    continuation = Continuation(sessionmaker, settings, instance=owner)
    segment = SegmentExecution(
        sessionmaker, settings, instance=owner, runtimes=runtimes, continuation=continuation
    )
    worker = RunWorker(
        sessionmaker,
        settings,
        instance=owner,
        segment=segment,
        continuation=continuation,
        model_builder=build_model,
        titles=TitleWriter(sessionmaker, settings, build_model),
        capacity=CapacityService(RuntimeConfig(settings, sessionmaker)),
    )
    return worker


def register_jobs(jobs: JobScheduler, worker: RunWorker, settings: Settings) -> None:
    if worker.executes:
        every = settings.run_recovery_interval_s
        jobs.register(worker.recovery, scope="instance", every=every, jitter=every * 0.3)
    jobs.register(worker.renewer, scope="instance", every=max(settings.run_lease_s / 3, 0.2))
