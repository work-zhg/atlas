"""改数据授权的人是谁。三种来源的规则不同，都在服务里按它判断，入口只管说清楚是哪一种。"""

from __future__ import annotations

from dataclasses import dataclass

from ..db.models import App, User

__all__ = ["GrantAuthority"]


@dataclass(frozen=True)
class GrantAuthority:
    #: 操作的人：要是这条数据的 Owner。应用以自身身份来时为空
    person: User | None
    #: 经开放接口来的应用：只能碰登记在自己名下的数据编码
    app: App | None = None
    #: 用户中心的 data:type_grant：可以改任何编码的整类授权
    can_grant_types: bool = False

    @classmethod
    def of_person(cls, user: User, *, can_grant_types: bool = False) -> GrantAuthority:
        """管理台：登录的人自己。"""
        return cls(user, can_grant_types=can_grant_types)

    @classmethod
    def of_app(cls, app: App, operator: User | None = None) -> GrantAuthority:
        """开放接口：应用代表一个人（operator）；不带人就是应用自身，只能写第一次授权、清理数据。"""
        return cls(operator, app)
