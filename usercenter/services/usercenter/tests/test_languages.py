from __future__ import annotations

from typing import Any

import pytest
from atlas_usercenter.settings import UCSettings, get_settings
from pydantic import ValidationError
from uc_testkit import Client, OpsClient, admin_client, make_user, root_id

ENGLISH = {"Accept-Language": "en-US"}


@pytest.fixture
def both(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "open_locales", ["zh-CN", "en-US"])


async def _enter(c: Client, account: str, temp: str, **body: Any) -> str | None:
    r = await c.post(
        "/api/v1/auth/login", {"account": account, "password": temp, **body}, headers=ENGLISH
    )
    assert r.status_code == 200, r.text
    return r.cookies.get("uc_locale")


async def test_only_chinese_is_open_at_first() -> None:
    c = Client()
    assert (await c.get("/api/v1/auth/locales")).json() == {
        "locales": [{"code": "zh-CN", "name": "简体中文"}]
    }
    await c.close()


async def test_first_login_keeps_the_language_and_timezone_of_the_page(both: None) -> None:
    admin = await admin_client()
    _, temp = await make_user(admin, "mei.lin", await root_id(admin))
    c = Client()
    assert await _enter(c, "mei.lin", temp, timezone="America/New_York") == "en-US"
    me = (await c.get("/api/v1/auth/me")).json()["user"]
    assert (me["locale"], me["timezone"]) == ("en-US", "America/New_York")
    again = await c.post(
        "/api/v1/auth/login",
        {"account": "mei.lin", "password": temp, "timezone": "Europe/Paris"},
        headers={"Accept-Language": "zh-CN"},
    )
    assert again.cookies.get("uc_locale") == "en-US"
    me = (await c.get("/api/v1/auth/me")).json()["user"]
    assert (me["locale"], me["timezone"]) == ("en-US", "America/New_York")
    await admin.close()
    await c.close()


async def test_unknown_browser_timezone_does_not_stop_login(both: None) -> None:
    admin = await admin_client()
    _, temp = await make_user(admin, "mei.lin", await root_id(admin))
    c = Client()
    await _enter(c, "mei.lin", temp, timezone="Mars/Base")
    assert (await c.get("/api/v1/auth/me")).json()["user"]["timezone"] == "Asia/Shanghai"
    await admin.close()
    await c.close()


async def test_change_my_language(both: None) -> None:
    c = await admin_client()
    r = await c.patch("/api/v1/me", {"locale": "en-US", "timezone": "Europe/London"})
    assert r.status_code == 200, r.text
    assert r.cookies.get("uc_locale") == "en-US"
    me = (await c.get("/api/v1/auth/me")).json()["user"]
    assert (me["locale"], me["timezone"]) == ("en-US", "Europe/London")
    bad = await c.patch("/api/v1/me", {"locale": "fr-FR"}, headers=ENGLISH)
    assert (bad.status_code, bad.json()["details"]["field"]) == (422, "locale")
    assert bad.json()["message"] == "This language isn't available yet"
    bad = await c.patch("/api/v1/me", {"timezone": "Mars/Base"})
    assert bad.json()["message"] == "没有这个时区：Mars/Base"
    assert (await c.patch("/api/v1/me", {"phone": "13800001111"})).status_code == 200
    assert (await c.get("/api/v1/auth/me")).json()["user"]["locale"] == "en-US"
    await c.close()


async def test_closing_a_language_turns_people_back_to_chinese(
    both: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = await admin_client()
    await c.patch("/api/v1/me", {"locale": "en-US"})
    monkeypatch.setattr(get_settings(), "open_locales", ["zh-CN"])
    r = await c.post("/api/v1/auth/refresh")
    assert r.status_code == 200, r.text
    assert r.cookies.get("uc_locale") == "zh-CN"
    assert (await c.get("/api/v1/auth/me")).json()["user"]["locale"] == "zh-CN"
    monkeypatch.setattr(get_settings(), "open_locales", ["zh-CN", "en-US"])
    assert (await c.get("/api/v1/auth/me")).json()["user"]["locale"] == "en-US"
    await c.close()


def test_the_list_of_open_languages_is_checked() -> None:
    assert UCSettings(open_locales=["en-US", "zh-CN"]).open_locales == ["zh-CN", "en-US"]
    for bad in (["en-US"], ["zh-CN", "xx"], []):
        with pytest.raises(ValidationError):
            UCSettings(open_locales=bad)


REPORTS = {
    "name": "报表平台",
    "description": "数据集和看板",
    "translations": {"en-US": {"name": "Reports"}},
    "operations": [
        {
            "module": "报表",
            "code": "report:manage",
            "name": "管理报表",
            "translations": {"en-US": {"module": "Reports", "name": "Manage reports"}},
        }
    ],
}


async def test_catalog_names_follow_the_reader_and_fall_back_to_chinese(both: None) -> None:
    ops = OpsClient()
    app = (await ops.put("/ops/v1/catalog/apps/report", REPORTS)).json()
    read = f"/ops/v1/apps/{app['id']}"
    ours = (await ops.get(read)).json()
    theirs = (await ops.get(read, headers=ENGLISH)).json()
    assert (ours["name"], theirs["name"]) == ("报表平台", "Reports")
    assert theirs["description"] == "数据集和看板"
    assert theirs["translations"]["zh-CN"]["name"] == "报表平台"
    (op,) = (await ops.get(f"{read}/operations", headers=ENGLISH)).json()
    assert (op["module"], op["name"]) == ("Reports", "Manage reports")
    await ops.close()


async def test_registering_again_without_names_keeps_the_ones_filled_in(both: None) -> None:
    ops = OpsClient()
    app = (await ops.put("/ops/v1/catalog/apps/report", REPORTS)).json()
    plain = {
        **REPORTS,
        "translations": None,
        "operations": [{"module": "报表", "code": "report:manage", "name": "管理报表和指标"}],
    }
    again = (await ops.put("/ops/v1/catalog/apps/report", plain)).json()
    assert again["translations"]["en-US"] == {"name": "Reports"}
    (op,) = (await ops.get(f"/ops/v1/apps/{app['id']}/operations")).json()
    assert op["name"] == "管理报表和指标"
    assert op["translations"]["en-US"] == {"module": "Reports", "name": "Manage reports"}
    await ops.close()


async def test_changing_only_the_english_name_counts_as_a_change(both: None) -> None:
    ops = OpsClient()
    app = (await ops.put("/ops/v1/catalog/apps/report", REPORTS)).json()
    body = {"version": app["version"], "translations": {"en-US": {"name": "BI"}}}
    url = f"/ops/v1/apps/{app['id']}"
    saved = (await ops.patch(url, body)).json()
    assert (saved["name"], saved["translations"]["en-US"]) == ("报表平台", {"name": "BI"})
    assert saved["version"] == app["version"] + 1
    late = await ops.patch(url, body)
    assert (late.status_code, late.json()["code"]) == (409, "VERSION_CONFLICT")
    await ops.close()
