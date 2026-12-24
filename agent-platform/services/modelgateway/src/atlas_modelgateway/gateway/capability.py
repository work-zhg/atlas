"""能力与参数（c4-model/modelgateway/code-gateway-capability.html）。

先看模型做不做得到（登记的接口、看图、工具、上下文），做不到就拒绝；做得到就按模型登记的参数过滤、
补默认值，带上这条线路的写法，算出 ParamPlan。★ 只出决定，不碰请求：改请求是格式领域读写器的事。
★ 换模型、接新模型都是改登记和写法（数据），这里没有按模型名、按厂商的规则。
"""

from __future__ import annotations

import hashlib

from ..shared.kernel import (
    ErrorCategory,
    GatewayError,
    ModelCaps,
    ParamPlan,
    RequestSummary,
    Route,
)
from ..shared.params import normalize

__all__ = ["CapabilityCheck", "CapabilityGate", "ParamPolicy", "ThinkingProvenance"]

#: 估算的输入超过上下文多少倍才拒绝：估算偏粗，宁可放过也不误拒
CONTEXT_SLACK = 1.2


class CapabilityCheck:
    """去掉会让结果出错的，一律拒绝：模型看不到图或文档也会照样回答，调用方发现不了。"""

    @staticmethod
    def violations(model: str, caps: ModelCaps, summary: RequestSummary) -> list[str]:
        found: list[str] = []
        if not caps.serves(summary.interface):
            label = summary.interface.label
            found.append(f"{model} 没有登记{label}接口，不能用来做{label}")
            return found
        if summary.has_images and not caps.vision:
            found.append(f"{model} 不能看图")
        if summary.has_documents and not caps.vision:
            found.append(f"{model} 不能读取文档")
        if summary.has_tools and not caps.tools:
            found.append(f"{model} 不能调用工具")
        return found

    @staticmethod
    def too_long(caps: ModelCaps, summary: RequestSummary) -> bool:
        """估算的输入明显超过了上下文。没登记上下文长度的不判，交给上游。"""
        if not caps.context_window:
            return False
        return summary.approx_input_tokens > caps.context_window * CONTEXT_SLACK


class ThinkingProvenance:
    """思考块的来源标记：标上来自哪个上游模型，换了上游就把历史里的思考块去掉。"""

    @staticmethod
    def stamp(route: Route) -> str:
        raw = f"{route.account.provider}/{route.upstream_model}".encode()
        return hashlib.sha256(raw).hexdigest()[:12]


class ParamPolicy:
    """按模型登记的参数整理调用方要的参数：没登记的、不在范围里的去掉，没给的补默认值。"""

    @staticmethod
    def decide(summary: RequestSummary, caps: ModelCaps, route: Route) -> ParamPlan:
        notes: list[str] = []
        max_output = summary.max_output
        if max_output and caps.max_output and max_output > caps.max_output:
            notes.append(
                f"最大输出 {max_output} 超过上限 {caps.max_output}，改成 {caps.max_output}"
            )
            max_output = caps.max_output
        resolved = normalize(
            summary.params,
            caps.params,
            account=str(route.account.uuid),
            max_output=max_output,
            off_max_effort=caps.off_max_effort,
        )
        return ParamPlan(
            upstream_model=route.upstream_model,
            params=resolved.values,
            style=route.style,
            custom_fields={p.key: p.field for p in caps.params if p.custom},
            max_output=max_output,
            strip_history_thinking=caps.history_thinking == "strip",
            stamp=ThinkingProvenance.stamp(route),
            notes=(*notes, *resolved.notes),
        )


class CapabilityGate:
    def check(self, model: str, caps: ModelCaps, summary: RequestSummary) -> None:
        """选线路之前：请求要的这个模型有没有承诺，没有就拒绝，不打到供应商。"""
        found = CapabilityCheck.violations(model, caps, summary)
        if found:
            raise GatewayError(ErrorCategory.BEYOND_CAPABILITY, "；".join(found))
        if CapabilityCheck.too_long(caps, summary):
            raise GatewayError.context_length_exceeded(
                f"大约 {summary.approx_input_tokens} token，{model} 最多 {caps.context_window}"
            )

    def plan(self, caps: ModelCaps, route: Route, summary: RequestSummary) -> ParamPlan:
        """选好线路之后：按模型登记的参数和这条线路的写法，算出参数怎么发。"""
        return ParamPolicy.decide(summary, caps, route)
