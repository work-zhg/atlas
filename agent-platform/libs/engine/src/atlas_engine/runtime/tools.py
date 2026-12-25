from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool, ToolException

from atlas_engine.contracts.tools import ToolContent, ToolSpec

__all__ = ["estimate_tokens", "to_langchain"]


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


def estimate_tokens(spec: ToolSpec) -> int:
    from langchain_core.utils.function_calling import convert_to_openai_tool

    from atlas_engine.kernel.tokens import estimate_text

    try:
        shape = convert_to_openai_tool(to_langchain(spec))
    except Exception:
        return estimate_text(spec.description)
    return estimate_text(json.dumps(shape, ensure_ascii=False))
