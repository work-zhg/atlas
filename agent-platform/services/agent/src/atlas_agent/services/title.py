from __future__ import annotations

import asyncio
import logging
from typing import Any

from atlas_base import localize
from atlas_engine.contracts.spec import ModelSpec
from atlas_engine.runtime.models import complete

from ..domain.model_builder import ModelBuilder
from ..i18n import t
from ..services.model_access import ModelResolver
from ..settings import Settings

logger = logging.getLogger(__name__)

_PROMPT = """为下面这段对话起一个标题。

要求：
- 用这段对话使用的语言写
- 中文不超过 20 个字，英文不超过 6 个单词
- 名词短语，不要动词开头
- 不要标点符号
- 不要"关于""如何""讨论"这类虚词
- 直接输出标题本身，不要任何解释

用户问：
{question}

助手答（节选）：
{answer}"""

_ANSWER_LIMIT = 500
_FALLBACK_LIMIT = 24
_MAX_OUTPUT_TOKENS = 2048


_TITLE_WIDTH = 20


def _width(ch: str) -> float:
    code = ord(ch)
    is_wide = (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or 0x3000 <= code <= 0x303F
        or 0xFF00 <= code <= 0xFF60
        or 0xAC00 <= code <= 0xD7AF
        or 0x3040 <= code <= 0x30FF
    )
    return 1.0 if is_wide else 0.5


def _truncate(text: str, budget: float = _TITLE_WIDTH) -> str:
    used = 0.0
    for i, ch in enumerate(text):
        used += _width(ch)
        if used > budget:
            cut_word = ch.isascii() and ch.isalnum() and text[i - 1 : i].isascii()
            return text[:i].rsplit(" ", 1)[0] if cut_word else text[:i].rstrip()
    return text


def _clean(raw: str) -> str:
    text = raw.strip().strip("“”\"'《》「」").rstrip("。.！!？?").strip()
    return _truncate(text)


def fallback_title(question: str) -> str:
    text = " ".join(question.split())
    return text[:_FALLBACK_LIMIT] or localize(t("bot.newChat"))


class TitleService:
    def __init__(self, settings: Settings, model_builder: ModelBuilder) -> None:
        self._settings = settings
        self._build_model = model_builder

    async def generate(self, question: str, answer: str) -> dict[str, Any]:
        try:
            async with asyncio.timeout(self._settings.titling_timeout_s):
                title = await self._ask_model(question, answer)
            if title:
                return {"title": title, "degraded": False}
        except TimeoutError:
            logger.info("标题生成超时（%.1fs），降级", self._settings.titling_timeout_s)
        except Exception:
            logger.warning("标题生成失败，降级", exc_info=True)

        return {"title": fallback_title(question), "degraded": True}

    async def _ask_model(self, question: str, answer: str) -> str:
        found = await ModelResolver(self._settings).for_purpose("title")
        if found is None:
            return ""
        chat = self._build_model(
            ModelSpec(
                model=found.model,
                provider=found.provider,  # type: ignore[arg-type]
                max_output_tokens=_MAX_OUTPUT_TOKENS,
                params={"thinking": "off"},
            ),
            base_url=found.endpoint.base_url,
            api_key=found.endpoint.api_key,
            headers=found.endpoint.headers,
        )
        prompt = _PROMPT.format(question=question, answer=answer[:_ANSWER_LIMIT])
        return _clean((await complete(chat, prompt)).text)
