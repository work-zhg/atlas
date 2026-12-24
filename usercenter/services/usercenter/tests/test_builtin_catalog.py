"""用户中心自带的操作码和内置角色。"""

from __future__ import annotations

from atlas_usercenter.catalog.builtin import BUILTIN

_CODES = {o.code for o in BUILTIN.operations}


def _role(code: str) -> set[str]:
    return next(set(r.operations) for r in BUILTIN.roles if r.code == code)


def test_roles_only_use_registered_codes_and_menus() -> None:
    menus = {m.code for m in BUILTIN.menus}
    for role in BUILTIN.roles:
        assert set(role.operations) <= _CODES, role.name
        assert len(role.operations) == len(set(role.operations)), role.name
        assert set(role.menus) <= menus, role.name


def test_user_admin_cannot_change_roles_or_grant_whole_data_types() -> None:
    """用户管理员能授权，不能改角色里有什么、不能授「某编码下全部数据」：否则能给自己提权。"""
    ops = _role("UC_USER_ADMIN")
    assert {"org:manage", "user:edit", "grant:manage", "position:manage", "role:view"} <= ops
    assert not {"role:manage", "data:view", "data:type_grant"} & ops


def test_super_admin_has_everything() -> None:
    assert _role("UC_SUPER") == _CODES
