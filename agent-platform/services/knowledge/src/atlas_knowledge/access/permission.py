"""知识库的库级权限判定 —— 用户中心数据权限（数据编码 AtlasKnowledgeBase，见 perms.py）。

    读（看到、检索、召回测试）        有效级别 ≥ READ
    写（上传、编辑分段、改检索设置）  有效级别 ≥ WRITE
    管（删除、共享、换向量模型）      有效级别 = OWNER（含「全部知识库 · Owner」）

★ 一律按 auth-uid（按谁的权限判，内网身份传递 §6、§8）：人直接操作时就是本人，
  Agent 运行时是它的数字员工（P2）。只剩这一套规则。
★ 看不到的库一律 404（不暴露存在性），看得到但不能改的才 403。
★ 公有的库（kb_dataset.visibility = public）：任何主体至少可读；写、管理照旧按数据权限。
★ 私有的库只看数据权限：不按创建人、角色、部门自己推断。没有文档级权限：能读库就能读库里全部文档。
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dataset
from ..errors import Forbidden, NotFound
from .auth import Principal
from .perms import LEVEL_RANK, DataPermissions

__all__ = [
    "DatasetAccess",
    "Visibility",
    "dataset_accesses",
    "load_dataset",
    "load_datasets",
    "readable_ids",
    "visibility",
    "visible_clause",
]


def _with_public(ds: Dataset, level: str) -> str:
    """公有的库：任何主体至少可读。"""
    if ds.visibility == "public" and LEVEL_RANK.get(level, 0) < LEVEL_RANK["READ"]:
        return "READ"
    return level


async def readable_ids(
    perms: DataPermissions,
    subject: str | None,
    dataset_ids: list[UUID],
    public: set[UUID] | frozenset[UUID] = frozenset(),
) -> set[UUID]:
    """内部调用（智能体运行时、会话 Pod 里的 MCP）：subject 能读（≥ READ）哪些库。

    ★ 绑定不是授权：每次都按这一轮的 auth-uid 问用户中心（有效级别含「全部知识库」授权）。
      一次问完这一轮的库；结果短缓存（settings.data_level_ttl_s），撤权最多滞后这么久。
    ★ 没有主体一个都读不到；用户中心里没有这个人（如数字员工已删除）按 NONE。
      用户中心不可用照常抛 Unavailable：不放行。
    """
    if not subject or not dataset_ids:
        return set()
    # 公有的库不用问用户中心（public：调用方查出来的公有库 id）
    ok = {d for d in dataset_ids if d in public}
    private = [d for d in dataset_ids if d not in public]
    levels = await perms.levels(subject, [str(d) for d in private])
    return ok | {d for d in private if LEVEL_RANK[levels[str(d)]] >= LEVEL_RANK["READ"]}


class Visibility:
    """一次查询用户中心，得到列表过滤条件与每个库的级别（列表页要显示「我的权限」）。"""

    def __init__(self, p: Principal, levels: dict[str, str], type_level: str) -> None:
        self.p = p
        self._levels = levels
        self._type = type_level

    @property
    def type_level(self) -> str:
        """「全部知识库」授权的级别（OWNER = 知识库管理员，也能管所有知识集）。"""
        return self._type

    @property
    def clause(self) -> ColumnElement[bool]:
        if LEVEL_RANK[self._type] >= LEVEL_RANK["READ"]:
            return true()
        readable = [UUID(i) for i in self._levels]
        public = Dataset.visibility == "public"
        return or_(public, Dataset.uuid.in_(readable)) if readable else public

    def level(self, ds: Dataset) -> str:
        own = self._levels.get(str(ds.uuid), "NONE")
        return _with_public(ds, own if LEVEL_RANK[own] >= LEVEL_RANK[self._type] else self._type)


async def visibility(perms: DataPermissions, p: Principal) -> Visibility:
    """列表：用户中心里可读的库；有「全部知识库」授权则全部。"""
    levels, type_level = await perms.accessible(p.auth_uid, "READ")
    return Visibility(p, levels, type_level)


async def visible_clause(perms: DataPermissions, p: Principal) -> ColumnElement[bool]:
    return (await visibility(perms, p)).clause


class DatasetAccess:
    def __init__(self, ds: Dataset, p: Principal, level: str) -> None:
        self.ds = ds
        self.p = p
        self.level = level

    @property
    def is_admin(self) -> bool:
        return self.level == "OWNER"

    @property
    def can_read(self) -> bool:
        return LEVEL_RANK[self.level] >= LEVEL_RANK["READ"]

    @property
    def can_write(self) -> bool:
        return LEVEL_RANK[self.level] >= LEVEL_RANK["WRITE"]

    def require_write(self) -> None:
        if not self.can_write:
            raise Forbidden("没有修改该知识库的权限")

    def require_admin(self) -> None:
        if not self.is_admin:
            raise Forbidden("只有知识库所有者可以执行该操作")


async def dataset_accesses(
    session: AsyncSession, perms: DataPermissions, dataset_uuids: Collection[UUID], p: Principal
) -> dict[UUID, DatasetAccess]:
    """这个人对这些库的权限：查一次库、问一次用户中心。

    不存在（已删）的库不在结果里；存在但读不到的在（can_read 为假），由调用方决定怎么处理。
    """
    rows = (await session.scalars(select(Dataset).where(Dataset.uuid.in_(dataset_uuids)))).all()
    levels = await perms.levels(p.auth_uid, [str(d.uuid) for d in rows])
    return {d.uuid: DatasetAccess(d, p, _with_public(d, levels[str(d.uuid)])) for d in rows}


async def load_datasets(
    session: AsyncSession, perms: DataPermissions, dataset_uuids: Sequence[UUID], p: Principal
) -> list[DatasetAccess]:
    """按给的顺序（去重）取库；有一个不存在或读不到就 404。"""
    found = await dataset_accesses(session, perms, dataset_uuids, p)
    out = [a for u in dict.fromkeys(dataset_uuids) if (a := found.get(u)) and a.can_read]
    if len(out) != len(set(dataset_uuids)):
        raise NotFound("知识库不存在")
    return out


async def load_dataset(
    session: AsyncSession, perms: DataPermissions, dataset_uuid: UUID, p: Principal
) -> DatasetAccess:
    return (await load_datasets(session, perms, [dataset_uuid], p))[0]
