from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from ..capability.selector import SELECT_PURPOSE, Ask, ask_found
from ..services.model_access import ModelResolver
from .writer import Write

if TYPE_CHECKING:
    from ..db.models import DescriptionProblem
    from ..providers.llm.model_builder import ModelBuilder
    from ..settings import Settings

__all__ = ["AGAIN_AFTER_S", "CompanyModel", "ModelDesk", "ModelNotReady"]

logger = logging.getLogger(__name__)

_WRITING_TOKENS = 4096
_WRITING_S = 120.0
AGAIN_AFTER_S = (2.0, 10.0, 30.0)


class ModelNotReady(RuntimeError):
    def __init__(self, problem: DescriptionProblem) -> None:
        super().__init__(problem)
        self.problem = problem


@dataclass(frozen=True)
class ModelDesk:
    ask: Ask
    write: Write


class CompanyModel:
    def __init__(self, settings: Settings, build_model: ModelBuilder) -> None:
        self._settings = settings
        self._build_model = build_model

    async def open(self) -> ModelDesk:
        if not await ModelResolver.purpose_configured(SELECT_PURPOSE):
            raise ModelNotReady("not_configured")
        found = await ModelResolver(self._settings).for_purpose(SELECT_PURPOSE)
        if found is None:
            raise ModelNotReady("unavailable")
        ask = partial(ask_found, self._build_model, found)

        async def once(prompt: str) -> str:
            async with asyncio.timeout(_WRITING_S):
                return await ask(prompt, max_tokens=_WRITING_TOKENS)

        async def write(prompt: str) -> str:
            for wait in AGAIN_AFTER_S:
                try:
                    return await once(prompt)
                except Exception as exc:
                    logger.info("模型没有回答，%g 秒后再问一次：%r", wait, exc)
                    await asyncio.sleep(wait)
            return await once(prompt)

        return ModelDesk(ask, write)
