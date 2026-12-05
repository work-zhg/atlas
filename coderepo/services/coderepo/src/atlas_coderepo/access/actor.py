"""Actor：一次请求的操作人（c4-model/coderepo/code-access.html 的 Actor、AuthSnapshot）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from .levels import InstanceLevel

__all__ = ["Actor", "AuthSnapshot", "Via"]


class Via(StrEnum):
    #: 人经 API 网关打开 coderepo-ui（X-Caller-App = gateway）
    GATEWAY = "gateway"
    #: Agent 平台的内部调用（X-Caller-App = atlas），X-Uid 是操作人
    ATLAS = "atlas"


@dataclass(frozen=True)
class AuthSnapshot:
    """用户中心给的授权快照里和本系统有关的部分。缓存 30 秒。"""

    name: str = ""
    account: str = ""
    #: 能不能用「代码仓库」应用（租户开通了、人在应用范围里）
    can_access: bool = False
    #: 「代码仓库实例」编码级（全部实例）的级别
    all_level: InstanceLevel = InstanceLevel.NONE
    #: 授给单个实例的级别
    by_instance: dict[UUID, InstanceLevel] = field(default_factory=dict)

    def level(self, instance_uuid: UUID) -> InstanceLevel:
        return max(self.all_level, self.by_instance.get(instance_uuid, InstanceLevel.NONE))


@dataclass(frozen=True)
class Actor:
    """操作人：用户中心 uid、租户、从哪来。

    数字员工自己不会是操作人：它的操作都由所有者经 Agent 平台发起。
    """

    uid: str
    tenant_uuid: UUID
    via: Via
    snapshot: AuthSnapshot

    @property
    def name(self) -> str:
        return self.snapshot.name or self.snapshot.account or self.uid

    def level(self, instance_uuid: UUID) -> InstanceLevel:
        return self.snapshot.level(instance_uuid)

    @property
    def all_level(self) -> InstanceLevel:
        return self.snapshot.all_level
