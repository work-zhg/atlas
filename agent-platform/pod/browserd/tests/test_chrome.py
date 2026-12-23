"""对着真的 Chrome（本机）：登录态进出、清站点、接管窗口、只管窗口的调试命令。

本机没有 Chrome 时跳过。不联网：本地存储走临时页面（请求都由 Fetch 回空页面），cookie 直接写；
接管窗口打开的地址打不开也不要紧，比较的是 cookie。开着的页面用本机的一个 http 源。
"""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

CHROME = next(
    (
        p
        for p in (
            os.environ.get("ATLAS_TEST_CHROME", ""),
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            shutil.which("chromium") or "",
            shutil.which("google-chrome") or "",
        )
        if p and Path(p).exists()
    ),
    None,
)
pytestmark = pytest.mark.skipif(CHROME is None, reason="本机没有 Chrome")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def chrome(tmp_path_factory: pytest.TempPathFactory) -> Iterator[int]:
    port = _free_port()
    profile = tmp_path_factory.mktemp("profile")
    log = tmp_path_factory.mktemp("log") / "chrome.log"
    with log.open("wb") as err:
        proc = subprocess.Popen(
            [
                str(CHROME),
                "--headless=new",
                f"--remote-debugging-port={port}",
                "--remote-debugging-address=127.0.0.1",
                f"--user-data-dir={profile}",
                # 和 Pod 里一样：Linux 容器、CI 机器上没有可用的用户命名空间，Chromium 的沙盒起不来
                *(["--no-sandbox"] if sys.platform == "linux" else []),
                "--no-first-run",
                "--no-default-browser-check",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=err,
        )
    deadline = time.monotonic() + 20
    from atlas_browserd.supervisor import cdp_version

    while cdp_version(port) is None:
        up = proc.poll() is None and time.monotonic() < deadline
        assert up, f"Chrome 没起来：{log.read_text(errors='replace')[-1500:]}"
        time.sleep(0.2)
    yield port
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture
async def cdp(chrome: int) -> AsyncIterator[object]:
    from atlas_browserd.cdp import connect

    async with connect(chrome) as session:
        yield session


@pytest.fixture
async def windows(chrome: int) -> AsyncIterator[object]:
    from atlas_browserd.rawcdp import browser_session

    async with browser_session(chrome) as ops:
        yield ops


def _cookie(domain: str, name: str, value: str) -> dict[str, object]:
    return {"name": name, "value": value, "domain": domain, "path": "/", "expires": -1}


async def test_import_export_and_forget(cdp: object) -> None:
    from atlas_browserd.state import StateIO

    io = StateIO(cdp)  # type: ignore[arg-type]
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
    # 别的站点不受影响
    assert [c["name"] for c in (await io.export(["ads.test"]))["cookies"]] == ["id"]


async def test_takeover_window_reports_the_sites_logged_into(
    cdp: object, windows: object, tmp_path: Path
) -> None:
    from atlas_browserd.paths import Paths
    from atlas_browserd.windows import TakeoverWindows

    paths = Paths(tmp_path)
    paths.ensure()
    takeover = TakeoverWindows(windows, paths)  # type: ignore[arg-type]
    await cdp.add_cookies([_cookie(".bank.test", "old", "1")])  # type: ignore[attr-defined]
    opened = await takeover.open("t-1", "about:blank")
    assert opened["reused"] is False
    again = await takeover.open("t-1", "about:blank")
    assert again == {"target": opened["target"], "reused": True}
    # 人在窗口里登录：网站写下新的 cookie
    await cdp.add_cookies(  # type: ignore[attr-defined]
        [_cookie("login.bank.test", "session", "s"), _cookie(".bank.test", "old", "1")]
    )
    closed = await takeover.close("t-1", state=cdp)  # type: ignore[arg-type]
    assert closed["domains"] == ["login.bank.test"]
    assert any(c["name"] == "session" for c in closed["state"]["cookies"])
    assert not (paths.takeovers / "t-1.json").exists()
    assert await _gone(windows, opened["target"])


async def test_device_takeover_only_closes_the_window(windows: object, tmp_path: Path) -> None:
    """电脑上：交还时不比较、不导出，只关窗口。"""
    from atlas_browserd.paths import Paths
    from atlas_browserd.windows import TakeoverWindows

    paths = Paths(tmp_path)
    paths.ensure()
    takeover = TakeoverWindows(windows, paths)  # type: ignore[arg-type]
    opened = await takeover.open("t-2", "about:blank#login", screen="thread-a")
    assert await takeover.close("t-2") == {"closed": True}
    assert await _gone(windows, opened["target"])
    assert await takeover.close("t-2") == {"closed": False}


async def test_window_ops_never_attach_to_pages(windows: object) -> None:
    """只管窗口的调试命令：开、置前、读 cookie 都不附着页面（附着了 Playwright 就会开 Runtime）。"""
    ops = windows
    target = await ops.new_window("about:blank#atlas-session-s1")  # type: ignore[attr-defined]
    await ops.activate(target)  # type: ignore[attr-defined]
    await ops.cookies()  # type: ignore[attr-defined]
    page = await ops.page(target)  # type: ignore[attr-defined]
    assert page is not None and page["url"].endswith("#atlas-session-s1")
    assert page["attached"] is False
    await ops.close(target)  # type: ignore[attr-defined]


#: 开着的页面：写一条本地存储，写完标题变成 ready
_WATCHED = """<!doctype html><title></title><script>
localStorage.setItem("token", "t-open");
document.title = "ready";
</script>"""


@pytest.fixture
def site() -> Iterator[str]:
    class Page(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = _WATCHED.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


async def _gone(windows: object, target: str) -> bool:
    """窗口关掉了没有，最多等 5 秒：Chromium 收到关窗口的命令就回话，窗口稍后才真的没了。"""
    deadline = time.monotonic() + 5
    while await windows.page(target) is not None:  # type: ignore[attr-defined]
        if time.monotonic() > deadline:
            return False
        await asyncio.sleep(0.05)
    return True


async def _until(windows: object, target: str, field: str, want: object) -> object:
    """等页面的某个字段（title、attached）变成 want，最多 5 秒；返回最后看到的值。"""
    deadline = time.monotonic() + 5
    while True:
        page = await windows.page(target)  # type: ignore[attr-defined]
        got = page.get(field) if page else None
        if got == want or time.monotonic() > deadline:
            return got
        await asyncio.sleep(0.1)


async def test_exporting_state_leaves_open_pages_alone(
    chrome: int, cdp: object, windows: object, site: str
) -> None:
    """★ 交还接管时导出登录态：开着的页面不能附着（附着了才能开 Runtime）。
    原先经 Playwright 导出，会话窗口里的 zhipin 当场认出、跳回空白（2026-11-17）。"""
    from atlas_browserd.state import StateIO

    target = await windows.new_window(site + "/")  # type: ignore[attr-defined]
    assert await _until(windows, target, "title", "ready") == "ready"

    exported = await StateIO(cdp).export(["127.0.0.1"])  # type: ignore[arg-type]

    # 本地存储照样读得到（在临时页面上读的同一份），临时页面也关掉了
    assert exported["origins"] == [
        {"origin": site, "localStorage": [{"name": "token", "value": "t-open"}]}
    ]
    pages = await windows.pages()  # type: ignore[attr-defined]
    ours = [str(p["targetId"]) for p in pages if str(p["url"]).startswith(site)]
    assert target in ours
    # 逐个：临时页面最多一个
    for other in ours:
        assert other == target or await _gone(windows, other)
    assert await _until(windows, target, "attached", True) is False

    # 对照：经 Playwright 连一下，同一个页面马上被附着 —— 上面的 False 不是判据失灵
    pytest.importorskip("playwright")
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        await p.chromium.connect_over_cdp(f"http://127.0.0.1:{chrome}")
        assert await _until(windows, target, "attached", True) is True
