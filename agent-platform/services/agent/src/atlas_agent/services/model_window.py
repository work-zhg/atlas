from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..repositories.model_catalog import ModelCatalogRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from ..providers.llm.model_platform import PlatformModel

__all__ = ["ModelWindow"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModelWindow:
    tokens: int
    assumed: bool = False

    @classmethod
    async def of(cls, session: AsyncSession, entry: PlatformModel, *, fallback: int) -> ModelWindow:
        if entry.max_input_tokens:
            return cls(entry.max_input_tokens)
        known = await ModelCatalogRepository(session).limits(entry.name)
        if known is not None:
            return cls(known[0])
        logger.warning("模型 %s 没登记上下文窗口，按 %d 清理和压缩", entry.name, fallback)
        return cls(fallback, assumed=True)
