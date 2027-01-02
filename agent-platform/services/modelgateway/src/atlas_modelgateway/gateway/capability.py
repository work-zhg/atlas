from __future__ import annotations

import hashlib

from atlas_base import joined

from ..i18n import t
from ..shared.kernel import (
    ErrorCategory,
    GatewayError,
    ModelCaps,
    ParamPlan,
    RequestSummary,
    Route,
    ThinkingSupport,
)
from ..shared.params import normalize

__all__ = ["CapabilityCheck", "CapabilityGate", "ParamPolicy", "ThinkingProvenance"]

CONTEXT_SLACK = 1.2


class CapabilityCheck:
    @staticmethod
    def violations(model: str, caps: ModelCaps, summary: RequestSummary) -> list[str]:
        found: list[str] = []
        if not caps.serves(summary.interface):
            label = summary.interface.label
            found.append(t("admit.noInterface", model=model, interface=label))
            return found
        if summary.has_images and not caps.vision:
            found.append(t("ability.noImages", model=model))
        if summary.has_documents and not caps.vision:
            found.append(t("ability.noDocuments", model=model))
        if summary.has_tools and not caps.tools:
            found.append(t("ability.noTools", model=model))
        return found

    @staticmethod
    def too_long(caps: ModelCaps, summary: RequestSummary) -> bool:
        if not caps.context_window:
            return False
        return summary.approx_input_tokens > caps.context_window * CONTEXT_SLACK


class ThinkingProvenance:
    @staticmethod
    def stamp(route: Route) -> str:
        raw = f"{route.account.provider}/{route.upstream_model}".encode()
        return hashlib.sha256(raw).hexdigest()[:12]


class ParamPolicy:
    @staticmethod
    def decide(summary: RequestSummary, caps: ModelCaps, route: Route) -> ParamPlan:
        notes: list[str] = []
        max_output = summary.max_output
        if max_output and caps.max_output and max_output > caps.max_output:
            notes.append(t("ability.outputCut", asked=max_output, most=caps.max_output))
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
            always_thinks=caps.thinking is ThinkingSupport.ALWAYS_ON,
            stamp=ThinkingProvenance.stamp(route),
            notes=(*notes, *resolved.notes),
        )


class CapabilityGate:
    def check(self, model: str, caps: ModelCaps, summary: RequestSummary) -> None:
        found = CapabilityCheck.violations(model, caps, summary)
        if found:
            raise GatewayError(ErrorCategory.BEYOND_CAPABILITY, joined(found))
        if CapabilityCheck.too_long(caps, summary):
            raise GatewayError.context_length_exceeded(
                t(
                    "ability.tooLong",
                    tokens=summary.approx_input_tokens,
                    model=model,
                    most=caps.context_window,
                )
            )

    def plan(self, caps: ModelCaps, route: Route, summary: RequestSummary) -> ParamPlan:
        return ParamPolicy.decide(summary, caps, route)
