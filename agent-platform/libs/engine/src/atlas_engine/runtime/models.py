from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.constants import TAG_NOSTREAM

from atlas_engine.contracts import UnsupportedProvider
from atlas_engine.contracts.spec import ModelSpec
from atlas_engine.i18n import t
from atlas_engine.runtime.compat import apply_litellm_compat
from atlas_engine.runtime.observe import ModelObserver, callback_for
from atlas_engine.runtime.translator import extract_text

apply_litellm_compat()


def build_chat_model(
    spec: ModelSpec,
    *,
    base_url: str,
    api_key: str,
    request_timeout_s: float,
    observers: Sequence[ModelObserver] = (),
    headers: Mapping[str, str] | None = None,
) -> BaseChatModel:
    spec.validate()
    callbacks = [callback_for(o) for o in observers]

    if spec.provider == "anthropic":
        return _build_anthropic(
            spec,
            base_url=base_url,
            api_key=api_key,
            timeout_s=request_timeout_s,
            callbacks=callbacks,
            headers=headers,
        )
    if spec.provider == "openai":
        return _build_openai(
            spec,
            base_url=base_url,
            api_key=api_key,
            timeout_s=request_timeout_s,
            callbacks=callbacks,
            headers=headers,
        )
    raise UnsupportedProvider(
        t("model.unknownProvider", provider=repr(spec.provider)), provider=spec.provider
    )


_DISPLAY = {"thinking_display": "summarized"}


def request_params(spec: ModelSpec) -> dict[str, Any]:
    return {**_DISPLAY, **dict(spec.params)}


def _build_anthropic(
    spec: ModelSpec,
    *,
    base_url: str,
    api_key: str,
    timeout_s: float,
    callbacks: list | None = None,
    headers: Mapping[str, str] | None = None,
) -> BaseChatModel:
    from langchain_anthropic import ChatAnthropic

    kwargs: dict[str, object] = {
        "model": spec.model,
        "anthropic_api_url": base_url,
        "anthropic_api_key": api_key,
        "max_tokens": spec.max_output_tokens,
        "stream_usage": True,
        "max_retries": 3,
        "default_request_timeout": timeout_s,
    }

    kwargs["model_kwargs"] = {"extra_body": {"params": request_params(spec)}}

    if callbacks:
        kwargs["callbacks"] = callbacks
    if headers:
        kwargs["default_headers"] = dict(headers)
    return ChatAnthropic(**kwargs)  # type: ignore[arg-type]


def _build_openai(
    spec: ModelSpec,
    *,
    base_url: str,
    api_key: str,
    timeout_s: float,
    callbacks: list | None = None,
    headers: Mapping[str, str] | None = None,
) -> BaseChatModel:
    try:
        from langchain_openai import ChatOpenAI
    except ImportError as exc:
        raise UnsupportedProvider(
            t("model.openaiMissing"),
            provider="openai",
        ) from exc

    kwargs: dict[str, object] = {
        "model": spec.model,
        "base_url": f"{base_url.rstrip('/')}/v1",
        "api_key": api_key,
        "max_tokens": spec.max_output_tokens,
        "timeout": timeout_s,
        "extra_body": {"params": request_params(spec)},
    }
    if callbacks:
        kwargs["callbacks"] = callbacks
    if headers:
        kwargs["default_headers"] = dict(headers)
    return ChatOpenAI(**kwargs)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Completion:
    text: str
    stop_reason: str | None = None


async def complete(model: Any, prompt: str) -> Completion:
    result = await model.ainvoke([HumanMessage(content=prompt)], config={"tags": [TAG_NOSTREAM]})
    meta = getattr(result, "response_metadata", None) or {}
    return Completion(
        text=extract_text(result.content),
        stop_reason=meta.get("stop_reason") or meta.get("finish_reason"),
    )
