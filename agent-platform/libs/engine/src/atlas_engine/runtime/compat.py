from __future__ import annotations

import contextlib
import logging
from typing import Any

logger = logging.getLogger(__name__)

_PATCHED = False
_METHOD = "_make_message_chunk_from_anthropic_event"


class _CompatDict(dict):
    def model_dump(self, *_: Any, **__: Any) -> dict:
        return dict(self)


def _normalize(event: Any) -> None:
    cm = getattr(event, "context_management", None)
    if isinstance(cm, dict) and not hasattr(cm, "model_dump"):
        with contextlib.suppress(AttributeError, ValueError):
            event.context_management = _CompatDict(cm)


def apply_litellm_compat() -> None:
    global _PATCHED
    if _PATCHED:
        return
    _PATCHED = True

    try:
        from langchain_anthropic import ChatAnthropic, chat_models
    except ImportError:
        return

    patched_any = False

    method = getattr(ChatAnthropic, _METHOD, None)
    if method is not None:

        def patched_method(self: Any, event: Any, *args: Any, **kwargs: Any) -> Any:
            _normalize(event)
            return method(self, event, *args, **kwargs)

        setattr(ChatAnthropic, _METHOD, patched_method)
        patched_any = True

    func = getattr(chat_models, _METHOD, None)
    if func is not None and not hasattr(ChatAnthropic, _METHOD):

        def patched_func(event: Any, *args: Any, **kwargs: Any) -> Any:
            _normalize(event)
            return func(event, *args, **kwargs)

        chat_models._make_message_chunk_from_anthropic_event = patched_func  # type: ignore[attr-defined]
        patched_any = True

    if not patched_any:
        logger.warning(
            "langchain-anthropic 的 %s 接缝已不存在，litellm 兼容补丁未生效；"
            "若流式调用报 model_dump 错误，请检查此处",
            _METHOD,
        )
    else:
        logger.debug("applied litellm×langchain-anthropic streaming compat patch")
