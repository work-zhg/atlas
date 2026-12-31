from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from atlas_engine.contracts import ApprovalMode
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.agent_access import AgentAccess
from ..auth.principal import Principal
from ..auth.uc import UCClient
from ..device.sessions import PlacementPolicy
from ..errors import NotFound
from ..i18n import t
from ..repositories.agent import AgentRepository
from ..repositories.device import DeviceRepository
from ..schemas.agent import AgentSpecIn
from ..services.run import ApprovalModePolicy, ModelPolicy

__all__ = ["CheckedPlan", "PlanCheck"]


@dataclass(frozen=True)
class CheckedPlan:
    agent: UUID
    device: UUID | None
    project_root: str | None
    model: str | None
    approval_mode: ApprovalMode | None

    def project_dir(self, workspace_dir: str) -> str | None:
        return None if self.project_root is None else f"{self.project_root}/{workspace_dir}"


class PlanCheck:
    def __init__(self, session: AsyncSession, principal: Principal, uc: UCClient | None) -> None:
        self._session = session
        self._me = principal
        self._access = AgentAccess(uc)

    async def check(
        self,
        *,
        agent: UUID,
        device: UUID | None,
        model: str | None,
        approval_mode: ApprovalMode | None,
    ) -> CheckedPlan:
        found = await AgentRepository(self._session).get(agent)
        if found is None:
            raise NotFound(t("agent.missing", agent_id=agent), agent_id=str(agent))
        row, version = found
        await self._access.require(self._me, row)
        self._access.require_open(row)
        ApprovalModePolicy.resolve(version.spec, None, approval_mode)
        chosen, root = await self._placed(AgentSpecIn.model_validate(version.spec), device)
        return CheckedPlan(
            agent=agent,
            device=chosen,
            project_root=root,
            model=ModelPolicy.resolve(version.spec, model),
            approval_mode=approval_mode,
        )

    async def _placed(
        self, spec: AgentSpecIn, device: UUID | None
    ) -> tuple[UUID | None, str | None]:
        if spec.kind != "cli" or spec.cli is None or spec.cli.placement != "device":
            return None, None
        cli = spec.cli.to_engine()
        placed = await PlacementPolicy(DeviceRepository(self._session)).choose(
            self._me.uid, cli, root_thread=self._me.uid, device=device
        )
        return placed.device_uuid, cli.default_project_dir.strip().rstrip("/")
