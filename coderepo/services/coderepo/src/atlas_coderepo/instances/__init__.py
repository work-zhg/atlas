"""实例领域：接入了哪些代码托管实例、每类实例能做什么、怎么连上它（表 cr_instance）。

不依赖别的领域；对各托管平台的适配器（CodeHost 的实现）是唯一的扩展点。
"""

from .factory import HealthSink, HostFactory
from .host import (
    CodeHost,
    HostGroup,
    HostInfo,
    HostKey,
    HostMember,
    HostProject,
    HostShare,
    HostUser,
    HostUserPage,
    InviteState,
    ProjectKind,
    ProjectRef,
    UserSpec,
)
from .kinds import CAPABILITY_TEXT, Capability, HostKind, HumanUsernameRule
from .model import HEALTH_TEXT, AccountRule, Health, Instance
from .registry import (
    ConnectSpec,
    DisconnectHandler,
    InstanceDisconnected,
    InstancePatch,
    InstanceRegistry,
)
from .repository import InstanceRepository

__all__ = [
    "CAPABILITY_TEXT",
    "HEALTH_TEXT",
    "AccountRule",
    "Capability",
    "CodeHost",
    "ConnectSpec",
    "DisconnectHandler",
    "Health",
    "HealthSink",
    "HostFactory",
    "HostGroup",
    "HostInfo",
    "HostKey",
    "HostKind",
    "HostMember",
    "HostProject",
    "HostShare",
    "HostUser",
    "HostUserPage",
    "HumanUsernameRule",
    "Instance",
    "InstanceDisconnected",
    "InstancePatch",
    "InstanceRegistry",
    "InstanceRepository",
    "InviteState",
    "ProjectKind",
    "ProjectRef",
    "UserSpec",
]
