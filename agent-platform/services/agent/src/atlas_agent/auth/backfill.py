"""存量 Agent 回填（数字员工设计 §12）：迁移 0023 之后执行一次，可重复执行。

对每个 Agent：
  1. 没有数字员工的补建（幂等，external_ref = agent id）。负责人 = 创建者
  2. 还没在用户中心登记的：创建者 = OWNER；已启用的再给根部门（含下级）READ ——
     保持上线前「人人可用」不突变（数字员工设计 §8.1）。已有授权的不动
权限类型不动：存量一律以人为权限（迁移 0023 的缺省），行为与上线前相同。

★ 按负责人分组，以他的身份调用户中心（X-Uid）：租户按负责人推（内网身份传递 §11）。
  一个负责人的智能体一次查授权、一次登记；补建数字员工用户中心只有单个的接口，逐个建。
★ 一个负责人的失败（如他在用户中心已不存在）记下来继续，最后汇总。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select

from ..db.models import Agent
from ..db.session import get_sessionmaker
from ..outbound import CallIdentity, use_identity
from ..services.agent_registrar import AgentRegistrar
from .catalog import AGENT_DATA
from .uc import UCClient, UCError

__all__ = ["backfill_agent_identity"]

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
    """一个负责人的智能体 → (补建了几个数字员工，登记了几个)。"""
    registrar = AgentRegistrar(uc)
    missing = [a for a in agents if a.digital_employee_uid is None]
    if not dry_run:
        # 逐个：一次性的补登记命令，用户中心一次建一个数字员工
        for agent in missing:
            await registrar.ensure_digital_employee(agent, owner=owner)
    acls = await uc.data_acls(AGENT_DATA, [str(a.agent_uuid) for a in agents])
    fresh = [a for a in agents if not acls[str(a.agent_uuid)]]
    if fresh and not dry_run:
        mine = {"permission": "OWNER", "subject_type": "USER", "subject_id": str(owner)}
        everyone = {
            "permission": "READ",
            "subject_type": "DEPT",
            "subject_id": await _root_dept(uc),
            "include_sub": True,
        }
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
