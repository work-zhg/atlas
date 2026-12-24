"""用户中心自带的操作码和内置角色：不连库。"""

from __future__ import annotations

from atlas_usercenter.builtin import MENUS, OPERATIONS, ROLES

_CODES = {code for _, code, _ in OPERATIONS}


def _role(code: str) -> set[str]:
    return next(set(ops) for c, _, _, ops, _ in ROLES if c == code)


def test_roles_only_use_registered_codes_and_menus() -> None:
    menus = {code for code, *_ in MENUS}
    for _, name, _, ops, role_menus in ROLES:
        assert set(ops) <= _CODES, name
        assert len(ops) == len(set(ops)), name
        assert set(role_menus) <= menus, name


def test_user_admin_cannot_change_roles_or_grant_whole_data_types() -> None:
    """用户管理员能授权，不能改角色里有什么、不能授「某编码下全部数据」：否则能给自己提权。"""
    ops = _role("UC_USER_ADMIN")
    assert {"org:manage", "user:edit", "grant:manage", "position:manage", "role:view"} <= ops
    assert not {"role:manage", "data:view", "data:type_grant"} & ops


def test_super_admin_has_everything() -> None:
    assert _role("UC_SUPER") == _CODES
