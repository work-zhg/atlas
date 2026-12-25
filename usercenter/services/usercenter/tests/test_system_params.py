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
    from atlas_usercenter.settings import UCSettings

    monkeypatch.setenv("ATLAS_UC_PASSWORD_MIN_LEN", "20")
    monkeypatch.setenv("ATLAS_UC_COOKIE_SECURE", "true")
    s = UCSettings()
    assert s.password_min_len == 8
    assert s.cookie_secure is True
