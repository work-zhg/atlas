from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import batched
from typing import Any
from uuid import UUID

from atlas_tenancy import TenantSweep
from atlas_ucclient import Grant
from sqlalchemy import select

from ..db.models import Agent
from ..db.session import get_sessionmaker
from ..outbound import CallIdentity, use_identity
from ..providers.mcp.gateway import McpGatewayClient
from ..services.agent_registrar import AgentRegistrar
from .catalog import AGENT_DATA
from .uc import UCClient, UCError

__all__ = ["BoundKeys", "backfill_agent_identity", "bind_mcp_keys"]

log = logging.getLogger("atlas_agent.auth")


async def backfill_agent_identity(uc: UCClient, *, dry_run: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {"digital_created": 0, "registered": 0, "failed": []}
    async with get_sessionmaker()() as session:
        by_owner: dict[UUID, list[Agent]] = {}
        for agent in await session.scalars(select(Agent).order_by(Agent.created_at)):
            by_owner.setdefault(agent.created_by_uuid, []).append(agent)
        # 逐个：一次性的补登记命令，一个所有者一个事务，中断了重跑接着补
        for owner, agents in by_owner.items():
            slugs = "、".join(a.slug for a in agents)
            use_identity(CallIdentity(uid=owner, auth_uid=owner))
            try:
                created, registered = await _backfill_owner(uc, owner, agents, dry_run=dry_run)
                await session.commit()
            except UCError as exc:
                await session.rollback()
                out["failed"].append(f"{slugs}：{exc.message}")
                log.warning("回填失败 agents=%s：%s", slugs, exc.message)
            else:
                out["digital_created"] += created
                out["registered"] += registered
            finally:
                use_identity(None)
    return out


async def _backfill_owner(
    uc: UCClient, owner: UUID, agents: Sequence[Agent], *, dry_run: bool
) -> tuple[int, int]:
    registrar = AgentRegistrar(uc)
    missing = [a for a in agents if a.digital_employee_uid is None]
    if not dry_run:
        # 逐个：一次性的补登记命令，用户中心一次建一个数字员工
        for agent in missing:
            await registrar.ensure_digital_employee(agent, owner=owner)
    acls = await uc.data_acls(AGENT_DATA, [str(a.agent_uuid) for a in agents])
    fresh = [a for a in agents if not acls[str(a.agent_uuid)]]
    if fresh and not dry_run:
        mine = Grant.user("OWNER", str(owner))
        everyone = Grant("READ", "dept", await _root_dept(uc), include_sub=True)
        await uc.data_grant_many(
            AGENT_DATA,
            {
                str(a.agent_uuid): [mine, everyone] if a.status == "enabled" else [mine]
                for a in fresh
            },
            names={str(a.agent_uuid): a.name for a in fresh},
        )
    return len(missing), len(fresh)


async def _root_dept(uc: UCClient) -> str:
    tree = await uc.depts_tree()
    return next(str(d["id"]) for d in tree if not d.get("parent_id"))


BIND_BATCH = 500


@dataclass
class BoundKeys:
    bound: int = 0
    bound_to_other: list[str] = field(default_factory=list)
    without_employee: list[str] = field(default_factory=list)
    failed_companies: int = 0


async def bind_mcp_keys(gateway_url: str) -> BoundKeys:
    client = McpGatewayClient(gateway_url)
    out = BoundKeys()

    async def fetch() -> list[tuple[UUID, UUID]]:
        async with get_sessionmaker()() as session:
            tenants = await session.scalars(select(Agent.tenant_uuid).distinct())
            return [(t, t) for t in tenants]

    async def bind(_: UUID) -> None:
        async with get_sessionmaker()() as session:
            agents = list(await session.scalars(select(Agent).order_by(Agent.created_at)))
        slugs = {str(a.agent_uuid): a.slug for a in agents}
        out.without_employee += [
            a.slug for a in agents if a.digital_employee_uid is None and a.status != "archived"
        ]
        known = [
            (str(a.agent_uuid), a.digital_employee_uid) for a in agents if a.digital_employee_uid
        ]
        # 逐个：一次报一批，一批最多 500 个
        for rows in batched(known, BIND_BATCH, strict=False):
            reply = await client.bind_client_keys(dict(rows))
            out.bound += int(reply["bound"])
            out.bound_to_other += [slugs[code] for code in reply["bound_to_other"]]

    _, out.failed_companies = await TenantSweep.each(fetch, bind)
    return out
