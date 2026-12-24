"""各系统用的公共客户端（atlas_ucclient）声明的返回，要和开放接口实际声明的一致。

两边各写一份：客户端不能依赖用户中心。字段名、类型、哪些可以没有，都在这里核对。
"""

from __future__ import annotations

from typing import Any, get_args, get_origin, get_type_hints, is_typeddict

import atlas_ucclient as client
import pytest
from atlas_usercenter.api import open as open_api
from atlas_usercenter.dataperm import read, views
from atlas_usercenter.directory import digital

PAIRS = [
    (client.UserInfo, open_api.OpenUserOut),
    (client.UserDetail, open_api.OpenUserInfoOut),
    (client.DeptInfo, open_api.OpenDeptOut),
    (client.TenantInfo, open_api.OpenTenantOut),
    (client.DigitalEmployeeInfo, digital.DigitalEmployeeOut),
    (client.GrantInfo, views.AclOut),
    (client.HolderInfo, read.HolderOut),
]


def _shape(tp: Any) -> Any:
    """类型 → 能比较的样子：TypedDict 展开成 {字段: (类型, 必有)}，不看类名。"""
    if is_typeddict(tp):
        hints = get_type_hints(tp)
        return {k: (_shape(v), k in tp.__required_keys__) for k, v in hints.items()}
    if args := get_args(tp):
        return (str(get_origin(tp)), sorted((_shape(a) for a in args), key=repr))
    return tp


@pytest.mark.parametrize(("ours", "theirs"), PAIRS, ids=lambda t: t.__name__)
def test_same_fields(ours: Any, theirs: Any) -> None:
    assert _shape(ours) == _shape(theirs)
