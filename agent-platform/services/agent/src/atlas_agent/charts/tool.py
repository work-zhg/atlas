from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from atlas_engine.contracts import Outcome, ToolEffect
from atlas_engine.contracts.tool_names import RENDER_CHART
from atlas_engine.contracts.tools import OnBreak, ToolResult, ToolSpec

from .catalog import FIELD_KEYS, ChartCatalog
from .data import WorkspaceReader
from .render import ChartRejected, ChartRendered, ChartRequest, ChartService, ChartSnapshot

__all__ = ["ChartArtifact", "ChartContext", "ChartTool", "PlatformToolResult", "RenderChartArgs"]

logger = logging.getLogger(__name__)

_TIMEOUT_S = 60
_ARGS = frozenset({"type", "title", "data", "data_file", "children", "options", *FIELD_KEYS})


@dataclass(frozen=True)
class ChartContext:
    thread_id: UUID
    run_id: UUID
    files: WorkspaceReader | None
    runtime: Literal["native", "cli"] = "native"


@dataclass(frozen=True)
class PlatformToolResult:
    text: str
    is_error: bool
    artifact: dict[str, Any] | None = None

    def wire(self) -> dict[str, Any]:
        return {"content": self.text, "isError": self.is_error}


class ChartArtifact:
    @staticmethod
    def of(snapshot: ChartSnapshot) -> dict[str, Any]:
        return {"chart": snapshot.to_json()}


def _given(value: Any) -> bool:
    return value is not None and value != ""


class RenderChartArgs:
    @staticmethod
    def parse(arguments: Mapping[str, Any]) -> ChartRequest:
        extras = {str(k): v for k, v in arguments.items() if k not in _ARGS}
        options: Any = arguments.get("options")
        if options is None:
            options = {}
        if extras and isinstance(options, Mapping):
            options = {**extras, **options}
        return ChartRequest(
            kind=arguments.get("type"),
            title=arguments.get("title"),
            data=arguments.get("data"),
            data_file=arguments.get("data_file") if _given(arguments.get("data_file")) else None,
            fields={k: arguments[k] for k in FIELD_KEYS if _given(arguments.get(k))},
            children=arguments.get("children"),
            options=options,
        )


class ChartTool:
    def __init__(self, service: ChartService | None = None) -> None:
        self._service = service or ChartService()

    @property
    def catalog(self) -> ChartCatalog:
        return self._service.catalog

    def for_segment(self, ctx: ChartContext) -> ToolSpec:
        files = ctx.files is not None

        async def call(**arguments: Any) -> ToolResult:
            outcome = await self._render(arguments, ctx)
            if isinstance(outcome, ChartRendered):
                return ToolResult(
                    content=outcome.receipt, artifact=ChartArtifact.of(outcome.snapshot)
                )
            return ToolResult(outcome.receipt, outcome=Outcome.NOT_RUN)

        return ToolSpec(
            name=RENDER_CHART,
            description=self.catalog.describe(files=files),
            parameters=self.catalog.parameters(files=files),
            call=call,
            effect=ToolEffect.READ,
            on_break=OnBreak.RERUN,
            timeout_s=_TIMEOUT_S,
        )

    def platform_tool(self, *, files: bool) -> dict[str, Any]:
        return {
            "name": RENDER_CHART,
            "description": self.catalog.describe(files=files),
            "inputSchema": self.catalog.parameters(files=files),
        }

    async def call_online(self, params: Mapping[str, Any], ctx: ChartContext) -> PlatformToolResult:
        arguments = params.get("arguments")
        if not isinstance(arguments, Mapping):
            return PlatformToolResult("参数要是对象，请按工具说明重新调用。", is_error=True)
        outcome = await self._render(arguments, ctx)
        if isinstance(outcome, ChartRendered):
            return PlatformToolResult(
                outcome.receipt, is_error=False, artifact=ChartArtifact.of(outcome.snapshot)
            )
        return PlatformToolResult(outcome.receipt, is_error=True)

    async def _render(
        self, arguments: Mapping[str, Any], ctx: ChartContext
    ) -> ChartRendered | ChartRejected:
        outcome = await self._service.render(RenderChartArgs.parse(arguments), ctx.files)
        if isinstance(outcome, ChartRendered):
            snap = outcome.snapshot
            logger.info(
                "run %s 画了一张图：%s，%d 行，%d 字节（%s）",
                ctx.run_id,
                snap.kind,
                snap.rows,
                snap.bytes,
                ctx.runtime,
            )
        else:
            logger.info(
                "run %s 的图被退回：%s（%s）",
                ctx.run_id,
                "、".join(f"{i.category}:{i.path}" for i in outcome.issues),
                ctx.runtime,
            )
        return outcome
