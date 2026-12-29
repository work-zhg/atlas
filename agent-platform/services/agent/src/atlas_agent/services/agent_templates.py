from __future__ import annotations

from atlas_engine.contracts.tool_names import CHART_TOOL
from atlas_engine.runtime.tool_registry import (
    ASK_USER_TOOL,
    BASH_TOOL,
    FILESYSTEM_TOOL,
    TODO_TOOL,
)
from pydantic import BaseModel

from ..i18n import t
from ..ops.setup import GeneralAgentTemplate
from ..schemas.agent import AgentSpecIn, CliSpecIn, KnowledgeSpecIn, ModelSpecIn

__all__ = ["AgentTemplateOut", "agent_templates"]


class AgentTemplateOut(BaseModel):
    id: str
    name: str
    description: str
    avatar_key: str
    spec: AgentSpecIn


_KBQA_PROMPT = t("template.kbqaPrompt")

_DATA_PROMPT = t("template.dataPrompt")


def _spec(**fields: object) -> AgentSpecIn:
    base: dict[str, object] = {
        "model": ModelSpecIn(model=""),
        "tool_names": [ASK_USER_TOOL, CHART_TOOL],
    }
    return AgentSpecIn.model_validate({**base, **fields})


def agent_templates(general: GeneralAgentTemplate) -> list[AgentTemplateOut]:
    general_spec = general.model_copy(update={"skills": [], "mcp_tools": []}).to_create("").spec
    return [
        AgentTemplateOut(
            id="blank",
            name=t("template.blank"),
            description=t("template.blankAbout"),
            avatar_key="general",
            spec=_spec(),
        ),
        AgentTemplateOut(
            id="general",
            name=general.name,
            description=general.description,
            avatar_key=general.avatar_key,
            spec=general_spec,
        ),
        AgentTemplateOut(
            id="coder",
            name=t("template.coding"),
            description=t("template.codingAbout"),
            avatar_key="coder",
            spec=_spec(kind="cli", cli=CliSpecIn(cli_type="claude-code"), tool_names=[]),
        ),
        AgentTemplateOut(
            id="kbqa",
            name=t("template.kbqa"),
            description=t("template.kbqaAbout"),
            avatar_key="support",
            spec=_spec(system_prompt=_KBQA_PROMPT, knowledge=KnowledgeSpecIn(scope="selected")),
        ),
        AgentTemplateOut(
            id="data",
            name=t("template.data"),
            description=t("template.dataAbout"),
            avatar_key="analyst",
            spec=_spec(
                system_prompt=_DATA_PROMPT,
                tool_names=[TODO_TOOL, ASK_USER_TOOL, FILESYSTEM_TOOL, BASH_TOOL, CHART_TOOL],
            ),
        ),
    ]
