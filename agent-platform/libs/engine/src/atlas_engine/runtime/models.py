"""ModelSpec → 聊天模型（LangChain BaseChatModel，文档 §4.3）。

★ server 不认识这个类型：它拿到的是一个不透明的模型对象，原样交回 engine（装配、摘要、
  complete）。框架类型只在 engine 里出现。

返回 BaseChatModel 而不是裸 SDK client，是因为 kernel 基于
LangGraph，要的就是这个类型 —— 现在建对，P4 不用重写。

模型参数（spec.params，key-value）原样放进请求体的 params 交给模型网关：这个模型登记了哪些
参数、没给的补什么、写成厂商的哪个字段，都由网关按登记处理（没登记的去掉）。
  · base_url：字段名是 anthropic_api_url，不是 base_url
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.constants import TAG_NOSTREAM

from atlas_engine.contracts import UnsupportedProvider
from atlas_engine.contracts.spec import ModelSpec
from atlas_engine.runtime.compat import apply_litellm_compat
from atlas_engine.runtime.observe import ModelObserver, callback_for
from atlas_engine.runtime.translator import extract_text

# 必须在构造任何 ChatAnthropic 之前打上（流式路径依赖它）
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
    """observers：模型调用的观察者（遥测），作为回调挂在构造器上。

    ★ 回调走构造器，不是事后改属性、也不是 with_config：with_config 会把模型包成
      RunnableBinding，而图要对它调 bind_tools —— 包一层之后那条路不可靠。构造器参数是
      LangChain 原生支持的，且对下游完全透明。
    ★ headers：调用端点带的请求头（server 的 ModelEndpoint），每个请求都带上。
    ★ request_timeout_s：单次请求的超时（流式时是两段数据之间的最大间隔），由部署配置给。
      不是「一轮的上限」—— 一轮仍然不限时。
    """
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
    raise UnsupportedProvider(f"未知 provider: {spec.provider!r}", provider=spec.provider)


#: 界面要展示思考正文（「正在思考…」里展开看）：没说就要摘要。模型没登记这个参数、或者这次
#: 没开思考，网关会去掉
_DISPLAY = {"thinking_display": "summarized"}


def request_params(spec: ModelSpec) -> dict[str, Any]:
    """这次调用请求体里的 params：智能体配置的参数，加上界面要的思考正文。"""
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
        # ★ 字段名是 anthropic_api_url，不是 base_url（0.3 与 1.5 都如此）
        "anthropic_api_url": base_url,
        "anthropic_api_key": api_key,
        "max_tokens": spec.max_output_tokens,
        # usage.updated 事件要 token 计数，必须开
        "stream_usage": True,
        # §13.1：429 与 5xx 由 SDK 自动指数退避重试；重试用尽后
        # 才会走到 errors.classify 分类成事件。
        "max_retries": 3,
        # ★ 单次请求的超时（流式时是两段数据之间的最大间隔）。早先没传，用的是 SDK 默认的
        #   600 秒：网关偶尔让流卡住时，一轮就干等 10 分钟、取消位也没机会被检查
        #   （2026-10-13 智能体评测撞到）。超时后由上面的 max_retries 重试。
        #   这不是「一轮的上限」—— 一轮仍然不限时，见 TurnDriver.run 的说明。
        "default_request_timeout": timeout_s,
    }

    # ★ 参数一律走请求体的 params，不写 thinking / output_config / temperature 这些厂商字段：
    #   SDK 不认 params，经 extra_body 带上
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
    """OpenAI 协议分支：参数同样走请求体的 params；prompt_cache 在此降级为 no-op。"""
    try:
        from langchain_openai import ChatOpenAI
    except ImportError as exc:  # 本期未接 OpenAI 协议模型
        raise UnsupportedProvider(
            "provider='openai' 需要 langchain-openai，本期未安装",
            provider="openai",
        ) from exc

    kwargs: dict[str, object] = {
        "model": spec.model,
        "base_url": f"{base_url.rstrip('/')}/v1",
        "api_key": api_key,
        "max_tokens": spec.max_output_tokens,
        "timeout": timeout_s,  # 同 _build_anthropic
        "extra_body": {"params": request_params(spec)},
    }
    if callbacks:
        kwargs["callbacks"] = callbacks
    if headers:
        kwargs["default_headers"] = dict(headers)
    return ChatOpenAI(**kwargs)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Completion:
    """一次单轮调用的结果：正文，和模型为什么停（max_tokens 截断时排查用）。"""

    text: str
    stop_reason: str | None = None


async def complete(model: Any, prompt: str) -> Completion:
    """单轮调用：一条用户消息 → 正文（标题生成、摘要、记忆补记用）。

    ★ 正文必须走 extract_text 而不是 str(content)：模型返回 content blocks 时（DeepSeek 的
      Anthropic 兼容层就是如此，块里还带 signature），str() 出来的是 Python repr。
    ★ 打 nostream：run 中途压缩时摘要是在图里调的，不打这个标签它的思考和正文会混进 messages
      流，被当成智能体这一轮的回答推给用户（会话 01a281f3 的第二轮）。图外调用不受影响。
    """
    result = await model.ainvoke([HumanMessage(content=prompt)], config={"tags": [TAG_NOSTREAM]})
    meta = getattr(result, "response_metadata", None) or {}
    return Completion(
        text=extract_text(result.content),
        stop_reason=meta.get("stop_reason") or meta.get("finish_reason"),
    )
