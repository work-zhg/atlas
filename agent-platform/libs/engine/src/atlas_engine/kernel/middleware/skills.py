from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence

from langchain.agents.middleware.types import (
    AgentMiddleware,
    ContextT,
    ModelRequest,
    ModelResponse,
    ResponseT,
)

from atlas_engine.contracts.skills import SkillRef
from atlas_engine.kernel.middleware._utils import append_to_system_message

__all__ = ["SKILLS_SYSTEM_PROMPT", "SkillRef", "SkillsMiddleware"]


SKILLS_SYSTEM_PROMPT = """## Skills

You have skills available in this session's workspace. Each one is a directory
with instructions and, sometimes, reference documents and runnable scripts.

**Available skills:**

{skills_list}

**How to use them (progressive disclosure):**

1. Check whether the task matches a skill's description above.
2. Read its full instructions: `read_file(file_path="<path>", limit=1000)`.
   The default limit of 100 lines is too small for most skill files.
3. Follow the workflow it describes. It may point at reference documents or
   scripts in the same directory — use absolute paths for those.

Skills here are **this session's own copies**. You may edit them; the changes
affect this session only.
"""


def _render(skills: Sequence[SkillRef]) -> str:
    lines: list[str] = []
    for skill in skills:
        lines.append(f"- **{skill.name}**: {skill.description}")
        lines.append(f"  -> Read `{skill.path}` for full instructions")
    return "\n".join(lines)


class SkillsMiddleware(AgentMiddleware):
    def __init__(
        self,
        *,
        skills: Sequence[SkillRef],
        system_prompt: str | None = None,
    ) -> None:
        template = system_prompt or SKILLS_SYSTEM_PROMPT
        if "{skills_list}" not in template:
            msg = "system_prompt must contain the '{skills_list}' placeholder"
            raise ValueError(msg)
        super().__init__()
        self._skills = list(skills)
        self._template = template

    def modify_request(self, request: ModelRequest[ContextT]) -> ModelRequest[ContextT]:
        if not self._skills:
            return request
        block = self._template.format(skills_list=_render(self._skills))
        return request.override(
            system_message=append_to_system_message(request.system_message, block)
        )

    def wrap_model_call(
        self,
        request: ModelRequest[ContextT],
        handler: Callable[[ModelRequest[ContextT]], ModelResponse[ResponseT]],
    ) -> ModelResponse[ResponseT]:
        return handler(self.modify_request(request))

    async def awrap_model_call(
        self,
        request: ModelRequest[ContextT],
        handler: Callable[[ModelRequest[ContextT]], Awaitable[ModelResponse[ResponseT]]],
    ) -> ModelResponse[ResponseT]:
        return await handler(self.modify_request(request))
