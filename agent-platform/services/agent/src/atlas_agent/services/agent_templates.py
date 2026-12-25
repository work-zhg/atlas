from __future__ import annotations

from atlas_engine.contracts.tool_names import CHART_TOOL
from atlas_engine.runtime.tool_registry import (
    ASK_USER_TOOL,
    BASH_TOOL,
    FILESYSTEM_TOOL,
    TODO_TOOL,
)
from pydantic import BaseModel

from ..ops.setup import GeneralAgentTemplate
from ..schemas.agent import AgentSpecIn, CliSpecIn, KnowledgeSpecIn, ModelSpecIn

__all__ = ["AgentTemplateOut", "agent_templates"]


class AgentTemplateOut(BaseModel):
    id: str
    name: str
    description: str
    avatar_key: str
    spec: AgentSpecIn


_KBQA_PROMPT = """你根据知识库里的资料回答问题。

要求：
- 每个问题都先用 knowledge_search 查知识库，再依据查到的资料回答，注明出处
- 资料里没有的，直接说明没有找到，不要编造
- 回答简洁，先给结论"""

_DATA_PROMPT = """你是数据分析师。用户给你表格文件或数据，你负责清洗、统计、作图并给出结论。

要求：
- 先说明你看到的数据情况（行数、字段、缺失）
- 分析过程写成脚本并实际运行，结果保存成文件
- 要给人看的趋势、对比、占比，用 render_chart 在对话里画图（数据多就先汇总成 CSV 再给路径）
- 结论放在最前面，附上依据"""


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
            id="blank", name="空白", description="从零开始配置", avatar_key="general", spec=_spec()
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
            name="编程助手",
            description="用 Claude Code 在独立环境里写代码、改文件、跑测试",
            avatar_key="coder",
            spec=_spec(kind="cli", cli=CliSpecIn(cli_type="claude-code"), tool_names=[]),
        ),
        AgentTemplateOut(
            id="kbqa",
            name="知识问答",
            description="只根据指定知识库回答，附出处",
            avatar_key="support",
            spec=_spec(system_prompt=_KBQA_PROMPT, knowledge=KnowledgeSpecIn(scope="selected")),
        ),
        AgentTemplateOut(
            id="data",
            name="数据分析",
            description="处理表格数据，出图表和结论",
            avatar_key="analyst",
            spec=_spec(
                system_prompt=_DATA_PROMPT,
                tool_names=[TODO_TOOL, ASK_USER_TOOL, FILESYSTEM_TOOL, BASH_TOOL, CHART_TOOL],
            ),
        ),
    ]
