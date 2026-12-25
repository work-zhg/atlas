from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from atlas_browserd import rawcdp, supervisor
from atlas_browserd.cdp import CdpSession
from atlas_browserd.paths import Paths
from atlas_browserd.rawcdp import CdpError, WindowOps
from atlas_browserd.state import StateIO
from atlas_browserd.windows import TakeoverWindows
from fake_chromium import FakeChromium


@pytest.fixture
def chromium() -> FakeChromium:
    return FakeChromium()


@pytest.fixture
async def windows(chromium: FakeChromium) -> AsyncIterator[WindowOps]:
    ops = WindowOps(chromium.connect())
    yield ops
    await ops.aclose()


@pytest.fixture
def cdp(windows: WindowOps) -> CdpSession:
    return CdpSession(windows)


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    found = Paths(tmp_path)
    found.ensure()
    return found


def _cookie(domain: str, name: str, value: str) -> dict[str, object]:
    return {"name": name, "value": value, "domain": domain, "path": "/", "expires": -1}


async def test_import_export_and_forget(cdp: CdpSession, chromium: FakeChromium) -> None:
    io = StateIO(cdp)
    bundle = {
        "cookies": [_cookie(".shop.test", "sid", "s1"), _cookie(".ads.test", "id", "a1")],
        "origins": [
            {"origin": "https://www.shop.test", "localStorage": [{"name": "token", "value": "t1"}]}
        ],
    }
    assert await io.import_(bundle) == {"cookies": 2, "origins": 1}
    exported = await io.export(["shop.test"], ["https://www.shop.test"])
    assert [(c["domain"], c["name"]) for c in exported["cookies"]] == [(".shop.test", "sid")]
    assert exported["origins"] == [
        {"origin": "https://www.shop.test", "localStorage": [{"name": "token", "value": "t1"}]}
    ]
    await io.forget("shop.test")
    after = await io.export(["shop.test"], ["https://www.shop.test"])
    assert after == {"cookies": [], "origins": []}
    assert [c["name"] for c in (await io.export(["ads.test"]))["cookies"]] == ["id"]
    assert chromium.pages == {}


async def test_an_origin_that_does_not_open_is_left_out(
    cdp: CdpSession, chromium: FakeChromium
) -> None:
    chromium.storage = {"https://a.test": {"k": "1"}, "https://b.test": {"k": "2"}}
    chromium.unreachable = {"https://a.test"}
    got = await cdp.local_storage(["https://a.test", "https://b.test"])
    assert [o["origin"] for o in got] == ["https://b.test"]
    assert chromium.pages == {}


async def test_takeover_window_reports_the_sites_logged_into(
    cdp: CdpSession, windows: WindowOps, paths: Paths, chromium: FakeChromium
) -> None:
    takeover = TakeoverWindows(windows, paths)
    await cdp.add_cookies([_cookie(".bank.test", "old", "1")])
    opened = await takeover.open("t-1", "https://bank.test/login")
    assert opened["reused"] is False
    again = await takeover.open("t-1", "https://bank.test/login")
    assert again == {"target": opened["target"], "reused": True}
    await cdp.add_cookies(
        [_cookie("login.bank.test", "session", "s"), _cookie(".bank.test", "old", "1")]
    )
    chromium.storage["https://bank.test"] = {"token": "t"}
    closed = await takeover.close("t-1", state=cdp)
    assert closed["domains"] == ["login.bank.test"]
    assert any(c["name"] == "session" for c in closed["state"]["cookies"])
    assert closed["state"]["origins"] == [
        {"origin": "https://bank.test", "localStorage": [{"name": "token", "value": "t"}]}
    ]
    assert not (paths.takeovers / "t-1.json").exists()
    assert await windows.page(opened["target"]) is None


async def test_device_takeover_only_closes_the_window(windows: WindowOps, paths: Paths) -> None:
    takeover = TakeoverWindows(windows, paths)
    opened = await takeover.open("t-2", "about:blank#login", screen="thread-a")
    assert await takeover.close("t-2") == {"closed": True}
    assert await windows.page(opened["target"]) is None
    assert await takeover.close("t-2") == {"closed": False}


async def test_window_ops_never_attach_to_pages(windows: WindowOps, chromium: FakeChromium) -> None:
    target = await windows.new_window("about:blank#atlas-session-s1")
    assert await windows.activate(target)
    await windows.cookies()
    page = await windows.page(target)
    assert page is not None and page["url"].endswith("#atlas-session-s1")
    assert page["attached"] is False
    await windows.close(target)
    await windows.close(target)
    assert await windows.activate(target) is False
    assert chromium.attached == []


async def test_exporting_state_leaves_open_pages_alone(
    cdp: CdpSession, chromium: FakeChromium
) -> None:
    site = "https://www.zhipin.test"
    chromium.storage[site] = {"token": "t-open"}
    target = chromium.open_page(site + "/")

    exported = await StateIO(cdp).export(["zhipin.test"])

    assert exported["origins"] == [
        {"origin": site, "localStorage": [{"name": "token", "value": "t-open"}]}
    ]
    assert list(chromium.pages) == [target]
    assert chromium.attached and target not in chromium.attached
    assert "Runtime.enable" not in chromium.calls


async def test_a_dropped_connection_fails_the_next_command(chromium: FakeChromium) -> None:
    connection = chromium.connect()
    ops = WindowOps(connection)
    await ops.pages()
    await connection.close()
    await ops.disconnected()
    with pytest.raises(CdpError, match="断了"):
        await ops.pages()


async def test_no_browser_is_a_plain_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(supervisor, "cdp_version", lambda port, timeout: None)
    with pytest.raises(CdpError, match="浏览器没在运行"):
        async with rawcdp.browser_session(1):
            pass
