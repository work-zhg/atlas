from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool, ToolException

from atlas_engine.contracts.tools import ToolContent, ToolSpec
from atlas_engine.kernel.tokens import estimate_text

__all__ = ["estimate_definition", "estimate_text", "to_langchain"]


class _ToolFailed(ToolException):
    def __init__(self, content: ToolContent) -> None:
        super().__init__(content if isinstance(content, str) else "工具调用失败")
        self.content = content


def _failed_content(error: ToolException) -> ToolContent:
    if isinstance(error, _ToolFailed):
        return error.content
    raise error


def to_langchain(spec: ToolSpec) -> BaseTool:
    async def run(**arguments: Any) -> tuple[ToolContent, Any]:
        result = await spec.call(**arguments)
        if isinstance(result, str):
            return result, None
        if result.is_error:
            raise _ToolFailed(result.content)
        return result.content, result.artifact

    return StructuredTool(
        name=spec.name,
        description=spec.description,
        args_schema=spec.parameters,
        coroutine=run,
        response_format="content_and_artifact",
        metadata=dict(spec.annotations) or None,
        handle_tool_error=_failed_content,
    )


def estimate_definition(name: str, description: str, parameters: Mapping[str, Any]) -> int:
    shape = {"name": name, "description": description, "parameters": parameters}
    return estimate_text(json.dumps(shape, ensure_ascii=False, default=str))
