from __future__ import annotations

import pytest
from atlas_acp.v1 import AgentCaps
from atlas_bridge.session.resume import OpenMethod, Plan, ResumePlanner

BOTH = AgentCaps(load_session=True, resume=True)
LOAD_ONLY = AgentCaps(load_session=True)
RESUME_ONLY = AgentCaps(resume=True)
NEITHER = AgentCaps()


@pytest.mark.parametrize(
    ("caps", "want", "expected"),
    [
        (BOTH, None, Plan(OpenMethod.NEW, "none")),
        (BOTH, "none", Plan(OpenMethod.RESUME, "none")),
        (RESUME_ONLY, "none", Plan(OpenMethod.RESUME, "none")),
        (LOAD_ONLY, "none", Plan(OpenMethod.LOAD, "full")),
        (BOTH, "full", Plan(OpenMethod.LOAD, "full")),
        (LOAD_ONLY, "full", Plan(OpenMethod.LOAD, "full")),
        (RESUME_ONLY, "full", Plan(OpenMethod.RESUME, "none")),
        (NEITHER, "none", Plan(OpenMethod.NEW, "none")),
        (NEITHER, "full", Plan(OpenMethod.NEW, "none")),
    ],
)
def test_plan(caps: AgentCaps, want: str | None, expected: Plan) -> None:
    assert ResumePlanner.plan(caps, want) == expected  # type: ignore[arg-type]
