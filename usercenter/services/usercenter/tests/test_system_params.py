"""系统参数（params.py）：密码规则、登录锁定、令牌有效期交给应用配置。

运营中心经 /ops/v1/configs 改，LiveParams 刷新后马上按新的判，不用改环境变量、不用重启。
"""

from __future__ import annotations

from atlas_appconfig import LiveParams
from atlas_usercenter.params import uc_config
from atlas_usercenter.settings import get_settings
from uc_testkit import Client, OpsClient


async def test_password_rule_changes_without_restart() -> None:
    config = uc_config()
    await config.register()
    live = LiveParams(get_settings(), config, poll_s=0)
    await live.start()
    ops, user = OpsClient(), Client()
    try:
        listed = {c["key"]: c for c in (await ops.get("/ops/v1/configs")).json()}
        entry = listed["password.min_length"]
        assert entry["default"] == 8 and entry["restart"] is False

        # 不合规的值改不进去（字段上的 ge=6）
        r = await ops.put(
            "/ops/v1/configs/password.min_length",
            {"value": 3, "expected_version": entry["version"]},
        )
        assert r.status_code == 422, r.text

        r = await ops.put(
            "/ops/v1/configs/password.min_length",
            {"value": 12, "expected_version": entry["version"]},
        )
        assert r.status_code == 200, r.text
        assert await live.refresh()
        assert get_settings().password_min_len == 12
        rules = (await user.get("/api/v1/auth/password-policy")).json()["password_rules"]
        assert rules["min_len"] == 12

        # 恢复默认：库里的值清掉，刷新后回到代码默认值
        version = (await ops.get("/ops/v1/configs/password.min_length")).json()["version"]
        r = await ops.put(
            "/ops/v1/configs/password.min_length", {"value": None, "expected_version": version}
        )
        assert r.status_code == 200, r.text
        assert await live.refresh()
        assert get_settings().password_min_len == 8
    finally:
        await live.stop()
        await ops.close()
        await user.close()


async def test_params_are_not_read_from_the_environment(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """系统参数不认环境变量里同名的（只有部署配置读环境变量）。"""
    from atlas_usercenter.settings import UCSettings

    monkeypatch.setenv("ATLAS_UC_PASSWORD_MIN_LEN", "20")
    monkeypatch.setenv("ATLAS_UC_COOKIE_SECURE", "true")
    s = UCSettings()
    assert s.password_min_len == 8
    assert s.cookie_secure is True
