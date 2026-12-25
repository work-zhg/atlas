from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from atlas_engine.contracts.spec import ModelSpec
from atlas_engine.runtime.summarize import Summarizer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..providers.llm.model_platform import ModelEndpoint
from ..repositories.run import RunRepository
from ..repositories.thread_context import ThreadContextRepository

logger = logging.getLogger(__name__)


def thread_summarizer(
    model_builder: Any,
    model: str,
    *,
    endpoint: ModelEndpoint,
    provider: str = "anthropic",
) -> Summarizer:
    def build(spec: ModelSpec) -> Any:
        return model_builder(
            spec, base_url=endpoint.base_url, api_key=endpoint.api_key, headers=endpoint.headers
        )

    return Summarizer(build, model=model, provider=provider)


def make_persist_hook(sessionmaker: async_sessionmaker[AsyncSession], thread_id: UUID):
    async def persist(payload: dict[str, Any]) -> None:
        kept_from = _message_id(payload.get("kept_from"))
        if kept_from is None:
            logger.warning("压缩结果没有保留区的起点，不存摘要 thread=%s", thread_id)
            return
        try:
            async with sessionmaker() as session:
                upto = await RunRepository(session).last_before(thread_id, kept_from)
                if upto is None:
                    logger.warning(
                        "保留区起点 %s 之前没有消息，不存摘要 thread=%s", kept_from, thread_id
                    )
                    return
                await ThreadContextRepository(session).save_summary(
                    thread_id, summary=str(payload.get("summary", "")), upto=upto
                )
                await session.commit()
        except Exception:
            logger.warning("摘要持久化失败 thread=%s", thread_id, exc_info=True)

    return persist


def _message_id(value: Any) -> UUID | None:
    try:
        return UUID(str(value)) if value else None
    except ValueError:
        return None


def make_failure_hook(sessionmaker: async_sessionmaker[AsyncSession], thread_id: UUID):
    async def record(failures: int) -> None:
        try:
            async with sessionmaker() as session:
                await ThreadContextRepository(session).record_failure(thread_id, failures)
                await session.commit()
        except Exception:
            logger.warning("记录压缩失败次数失败 thread=%s", thread_id, exc_info=True)

    return record
