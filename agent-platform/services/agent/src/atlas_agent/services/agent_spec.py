from __future__ import annotations

from dataclasses import replace

from atlas_engine.contracts.spec import AgentSpec

from ..db.models import Agent, AgentVersion
from ..schemas.agent import AgentSpecIn

__all__ = ["spec_of"]


def spec_of(version: AgentVersion, agent: Agent | None) -> AgentSpec:
    given = AgentSpecIn.model_validate(version.spec)
    if agent is None:
        return given.to_engine(slug="agent", name="agent")
    return replace(
        given.to_engine(slug=agent.slug, name=agent.name),
        description=agent.description or "",
        auto_select=given.selects_automatically(agent.auth_subject),
    )
