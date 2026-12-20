"""ConfigKey：代码里的一个配置声明，通常写成模块级常量。

    MAX_PODS = ConfigKey("sandbox.max_pods", int, default=10, description="每人同时几个沙箱")

类型从 Python 注解得出，泛型参数让 AppConfig.get() 的返回值有静态类型。

作用域（scope）：SYSTEM 是系统参数，全系统一份，只有运营中心能改；TENANT 是租户设置，每个租户
一份，读的时候按「本租户的值 → 系统值 → 代码默认值」取。登记后不能改，要改就换一个 key 名。

restart：进程启动时就用掉的参数，改了要重启才生效（管理界面上标出来）。
check：类型之外的校验（取值范围、可选值），保存时调；不合规抛异常（说明给改的人看）。
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .types import TypeMismatch, ValueType

__all__ = ["ConfigKey", "ConfigScope"]


class ConfigScope(StrEnum):
    #: 系统参数：全系统一份，不含任何租户内容，只有运营中心能改
    SYSTEM = "system"
    #: 租户设置：每个租户一份，没改过的租户用系统值
    TENANT = "tenant"


#: 名字只能用小写字母、数字、点、下划线和连字符
NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")


@dataclass(frozen=True, init=False)
class ConfigKey[T]:
    name: str
    type: ValueType
    default: T
    description: str = field(default="")
    scope: ConfigScope = field(default=ConfigScope.SYSTEM)
    restart: bool = field(default=False)
    check: Callable[[Any], Any] | None = field(default=None, compare=False, repr=False)

    def __init__(
        self,
        name: str,
        annotation: Any,
        *,
        default: T,
        description: str = "",
        scope: ConfigScope = ConfigScope.SYSTEM,
        restart: bool = False,
        check: Callable[[Any], Any] | None = None,
    ) -> None:
        if not NAME.match(name):
            raise ValueError(f"配置名只能用小写字母、数字、点、下划线和连字符：{name!r}")
        value_type = ValueType.of(annotation)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "type", value_type)
        object.__setattr__(self, "default", value_type.validate(default))
        object.__setattr__(self, "description", description)
        object.__setattr__(self, "scope", ConfigScope(scope))
        object.__setattr__(self, "restart", restart)
        object.__setattr__(self, "check", check)

    def check_value(self, value: Any) -> Any:
        """按类型和 check 校验一个要写进去的值，返回规整后的值；不合规抛 TypeMismatch。"""
        value = self.type.validate(value)
        if self.check is None:
            return value
        try:
            checked = self.check(value)
        except Exception as exc:
            raise TypeMismatch(f"配置 {self.name} 的值 {value!r} 不合规：{_brief(exc)}") from exc
        return value if checked is None else checked


def _brief(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            return "；".join(str(e.get("msg", "")) for e in errors())  # pydantic ValidationError
        except Exception:
            pass
    return str(exc)
