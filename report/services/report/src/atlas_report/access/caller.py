"""一次请求的身份（c4-model/report/code-access.html 的 Caller、GrantSnapshot、DatasetRef）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from .catalog import ReportCatalog

__all__ = ["Caller", "DatasetRef", "GrantSnapshot", "Visibility"]


class Visibility(StrEnum):
    #: 本企业里人人能看，记在数据集上本地判，不进用户中心
    PUBLIC = "public"
    #: 接用户中心的数据权限：数据集登记成「报表数据集」的一个数据对象
    PRIVATE = "private"


@dataclass(frozen=True)
class DatasetRef:
    """判权限只需要的两样：哪个数据集、公开还是私有。由数据集领域给出。"""

    dataset_uuid: UUID
    name: str
    visibility: Visibility


@dataclass(frozen=True)
class GrantSnapshot:
    """用户中心算好的一个人的授权（授给部门、角色的已由用户中心展开）。按企业 + 人缓存 30 秒。"""

    tenant_uuid: UUID
    name: str = ""
    account: str = ""
    #: 能不能进报表平台（企业开通了、这个人在应用范围里）
    can_access: bool = False
    operations: frozenset[str] = frozenset()
    #: 「报表数据集」编码级授权（全部私有数据集都能看）
    all_datasets: bool = False
    #: 逐个授的私有数据集
    datasets: frozenset[UUID] = field(default_factory=frozenset)

    def readable(self, ref: DatasetRef) -> bool:
        if ref.visibility is Visibility.PUBLIC:
            return True
        return self.all_datasets or ref.dataset_uuid in self.datasets


@dataclass(frozen=True)
class Caller:
    """一次请求的身份。各领域只收它，不自己读请求头。

    tenant_uuid   X-Tenant-Id，已和授权快照里这个人所属的企业核对过
    auth_uid      按谁判权限：X-Auth-Uid，没有就是 X-Uid（第二期智能体问数时是提问的人）
    operator_uid  谁在操作：X-Uid（看板主人、数据集所有者记它）
    """

    tenant_uuid: UUID
    auth_uid: str
    operator_uid: str
    snapshot: GrantSnapshot
    manage_operation: str = ReportCatalog.OP_MANAGE

    @property
    def manager(self) -> bool:
        """报表管理员：添加分析库、建改数据集、改任何看板。看私有数据集的数照样要数据权限。"""
        return self.manage_operation in self.snapshot.operations

    @property
    def name(self) -> str:
        return self.snapshot.name or self.snapshot.account or self.operator_uid

    def readable(self, ref: DatasetRef) -> bool:
        return self.snapshot.readable(ref)
