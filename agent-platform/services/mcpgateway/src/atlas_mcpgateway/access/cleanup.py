from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope, TenantSweep
from atlas_ucclient import CreatedDigital, DigitalGrants
from sqlalchemy import func, select, update

from ..db.models import DATA_SERVER, DATA_TOOL, ApiKey, McpDataObject
from ..errors import GatewayError
from ..settings import get_settings
from .objects import DataObjectRegistry
from .usercenter import UserCenter

logger = logging.getLogger(__name__)

__all__ = ["Retired", "StandInCleanup", "Survey"]


@dataclass(frozen=True)
class Survey:
    unmoved: int
    stand_ins: Sequence[CreatedDigital]
    granted_elsewhere: Mapping[str, Sequence[str]]


@dataclass(frozen=True)
class Retired:
    done: int
    waiting: Sequence[CreatedDigital]
    failed: Mapping[str, str]
    tools_left: int


def _elsewhere(grants: DigitalGrants) -> list[str]:
    app = get_settings().uc_app_code
    data = [
        f"{d['app']} · {d['data_code']} · {d['data_name'] or d['data_id']}（{d['permission']}）"
        for d in grants["data"]
        if d["app"] != app or d["data_code"] not in (DATA_SERVER, DATA_TOOL)
    ]
    return data + [f"角色 · {name}" for name in grants["roles"]]


class StandInCleanup:
    def __init__(self, sessions: Sessions, uc: UserCenter) -> None:
        self._sessions = sessions
        self._uc = uc

    async def survey(self) -> Survey:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                unmoved = await session.scalar(
                    select(func.count(ApiKey.id)).where(ApiKey.moved.is_(False))
                )
        stand_ins = await self._uc.stand_ins()
        grants = await self._uc.stand_in_grants([s["id"] for s in stand_ins])
        elsewhere = {uid: found for uid, g in grants.items() if (found := _elsewhere(g))}
        return Survey(int(unmoved or 0), stand_ins, elsewhere)

    async def retire(self, stand_ins: Sequence[CreatedDigital]) -> Retired:
        waiting: list[CreatedDigital] = []
        failed: dict[str, str] = {}
        # 逐个：注销不可逆，用户中心一次只注销一个，一个没成不挡后面的
        for stand_in in stand_ins:
            try:
                if not await self._uc.retire_stand_in(stand_in["id"]):
                    waiting.append(stand_in)
            except GatewayError as exc:
                logger.warning("替身 %s 没有注销成：%s", stand_in["id"], exc)
                failed[stand_in["id"]] = str(exc)
        left = [UUID(s["id"]) for s in waiting] + [UUID(uid) for uid in failed]
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                await session.execute(
                    update(ApiKey)
                    .where(ApiKey.subject_uid.is_not(None), ApiKey.subject_uid.not_in(left))
                    .values(subject_uid=None)
                )
                await session.commit()
        _, tools_left = await TenantSweep.each(self._tenants_with_tools, self._drop_tools)
        done = len(stand_ins) - len(waiting) - len(failed)
        return Retired(done, waiting, failed, tools_left)

    async def _tenants_with_tools(self) -> list[tuple[UUID, UUID]]:
        async with self._sessions() as session:
            tenants = await session.scalars(
                select(McpDataObject.tenant_uuid)
                .where(McpDataObject.data_code == DATA_TOOL)
                .distinct()
            )
            return [(t, t) for t in tenants]

    async def _drop_tools(self, _: UUID) -> None:
        async with self._sessions() as session:
            registry = DataObjectRegistry(session)
            rows = await registry.all_tools()
            await self._uc.drop(DATA_TOOL, [r.data_id for r in rows])
            await registry.remove(rows)
            await session.commit()
