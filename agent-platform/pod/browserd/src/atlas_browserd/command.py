from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .paths import CDP_PORT, Paths
from .screens import ScreenTable, Slot
from .supervisor import ready, start_detached, wait

__all__ = ["SessionWindow", "main"]

SESSION_ENV = "ATLAS_BROWSER_SESSION"
SCREEN_ENV = "ATLAS_BROWSER_SCREEN"
CONNECT_SOCKET_ENV = "ATLAS_CONNECT_SOCKET"
_START_WAIT_S = 60.0

USAGE = """用法：browser <子命令> [参数]

快照（读页面清单、按编号点；纯文本模型也能用）：
  browser open <网址>            在你自己的窗口里打开网址
  browser snapshot               拍快照：把页面的无障碍树写进文件，输出里给路径，读它找元素编号
  browser click <编号>            点击（编号如 e8，来自最近一次快照）
  browser fill <编号> <文字>      填写输入框
  browser type <文字> · press <键> · select <编号> <值> · check <编号>
  browser screenshot             截图写进文件（能看图时读它）
  browser go-back · reload
  页面一变，旧编号就作废，要重新 snapshot。其余子命令见 playwright-cli --help。

computer use（看截图、用系统键鼠；要能看图；检测自动化的网站只用这一种）：
  browser look                   截你这一块屏幕（1280×720），输出里给路径，读它
  browser tap <x> <y>            点击截图上的坐标 · double-tap <x> <y> 双击
  browser drag <x1> <y1> <x2> <y2>        拖动（滑块）
  browser scroll <x> <y> <up|down|left|right> [格数]
  browser key <键>               按键：Enter、Tab、Escape、ctrl+a……
  browser paste <文字>           把文字粘贴进当前输入框（中文也行）
  browser copy-page              全选、复制，取整页纯文本
  browser go <网址>              在地址栏里输入网址、回车
  每个动作做完会自动再截一张，输出里给路径：看它确认点中了没有。

下载：
  browser downloads              下载目录里最近的文件：完成、下载中、卡住、等确认、是不是错误页
  browser downloads --wait [秒]  等下载完（默认最多 60 秒）再列。下载目录是固定的，不用自己找

遇到登录、验证码：请用户接管（request_takeover）。
一个会话只用自己的这一个窗口：不要开新标签页（后台标签页里点不动）。"""


def _cli() -> str:
    found = shutil.which("playwright-cli")
    if found is None:
        raise SystemExit("browser：没有 playwright-cli（浏览器组件没装全）")
    return found


def _ensure_daemon(paths: Paths) -> dict[str, Any]:
    marker = ready(paths)
    if marker is not None and not os.environ.get(CONNECT_SOCKET_ENV):
        return marker
    if sock := os.environ.get(CONNECT_SOCKET_ENV):
        _ask_connector(sock, {"cmd": "browser.ensure"})
    elif marker is None:
        start_detached(paths)
    marker = wait(paths, _START_WAIT_S)
    if marker is None:
        raise SystemExit(f"browser：浏览器没有起来（日志在 {paths.log}）")
    return marker


def _ask_connector(path: str, request: dict[str, Any]) -> dict[str, Any]:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(_START_WAIT_S + 30)
            conn.connect(path)
            conn.sendall(json.dumps(request).encode() + b"\n")
            raw = b""
            while not raw.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                raw += chunk
    except OSError as exc:
        raise SystemExit(f"browser：连接器没在运行，浏览器起不来（{exc}）") from exc
    answer = json.loads(raw or b"{}")
    if answer.get("error"):
        raise SystemExit(f"browser：{answer['error']}")
    return answer


class SessionWindow:
    def __init__(self, paths: Paths, session: str, screen: str, marker: dict[str, Any]) -> None:
        self._paths = paths
        self._session = session
        self._screen = screen
        self._cdp = marker.get("cdp")
        self._record = paths.sessions / f"{_safe(session)}.json"
        try:
            self._known: dict[str, Any] = json.loads(self._record.read_text())
        except (OSError, ValueError):
            self._known = {}
        self.target = ""
        self.slot = Slot(0)

    @property
    def tag(self) -> str:
        return f"about:blank#atlas-session-{self._session}"

    def ensure(self) -> tuple[str, Slot]:
        self.slot = ScreenTable(self._paths).acquire(self._screen)
        known = self._known if self._known.get("cdp") == self._cdp else {}
        self.target = asyncio.run(self._ensure(known.get("target"), known.get("slot")))
        if self.target != known.get("target"):
            known = {}
        self._known = {**known, "cdp": self._cdp, "target": self.target, "slot": self.slot.index}
        self._save()
        return self.target, self.slot

    async def _ensure(self, target: str | None, slot: int | None) -> str:
        from .rawcdp import browser_session

        async with browser_session() as windows:
            if target and await windows.page(target) is not None:
                if slot != self.slot.index:
                    await windows.move_target(target, self.slot.bounds)
                return target
            return await windows.new_window(self.tag, self.slot.bounds)

    def attach_cli(self, cli: str, out: Path) -> None:
        base = [cli, f"-s={self._session}"]
        if self._known.get("cli") != self._cdp:
            config = self._paths.sessions / f"{_safe(self._session)}.config.json"
            config.write_text(json.dumps({"outputDir": str(out), "outputMode": "file"}))
            subprocess.run([*base, "detach"], capture_output=True, check=False)
            attached = subprocess.run(
                [*base, f"--config={config}", "attach", f"--cdp=http://127.0.0.1:{CDP_PORT}"],
                capture_output=True,
                text=True,
                check=False,
            )
            if attached.returncode != 0:
                raise SystemExit(
                    f"browser：连不上浏览器：{attached.stderr.strip() or attached.stdout}"
                )
            self._known["cli"] = self._cdp
            self._known.pop("cli_target", None)
        if self._known.get("cli_target") != self.target:
            self._select(base)
            self._known["cli_target"] = self.target
        self._save()

    def _select(self, base: list[str]) -> None:
        url = asyncio.run(self._url()) or self.tag
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            listed = subprocess.run(
                [*base, "tab-list"], capture_output=True, text=True, check=False
            ).stdout
            found = [
                m.group(1)
                for line in listed.splitlines()
                if url in line and (m := re.match(r"\s*-\s*(\d+):", line))
            ]
            if found:
                if len(found) > 1:
                    print(
                        f"browser：有 {len(found)} 个窗口开着同一个网址，选了第一个；"
                        "快照不对的话先 browser go-back 再 snapshot",
                        file=sys.stderr,
                    )
                subprocess.run([*base, "tab-select", found[0]], capture_output=True, check=False)
                return
            time.sleep(0.2)

    async def _url(self) -> str | None:
        from .rawcdp import browser_session

        async with browser_session() as windows:
            page = await windows.page(self.target)
        return str(page.get("url") or "") if page else None

    def _save(self) -> None:
        self._record.write_text(json.dumps(self._known))


def _with_output_file(args: list[str], out: Path) -> list[str]:
    suffix = {"snapshot": "yml", "screenshot": "png"}.get(args[0])
    if suffix is None or any(a.startswith("--filename") for a in args[1:]):
        return args
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return [*args, f"--filename={out / f'{args[0]}-{stamp}-{os.getpid()}.{suffix}'}"]


def _safe(session: str) -> str:
    return "".join(ch for ch in session if ch.isalnum() or ch in "-_") or "default"


class BrowserCommand:
    def __init__(self, paths: Paths) -> None:
        self._paths = paths
        self._session = _safe(os.environ.get(SESSION_ENV, "") or "default")
        self._screen = os.environ.get(SCREEN_ENV, "") or self._session

    def run(self, args: list[str]) -> int:
        from .screen import COMMANDS, OutOfBlock, ScreenDesk

        if args[0] == "downloads":
            return self.downloads(args[1:])
        paths, session = self._paths, self._session
        paths.ensure()
        out = Path.cwd() / ".atlas" / session / "browser"
        out.mkdir(parents=True, exist_ok=True)
        marker = _ensure_daemon(paths)
        window = SessionWindow(paths, session, self._screen, marker)
        target, slot = window.ensure()
        if args[0] in COMMANDS:
            try:
                print(ScreenDesk(paths, target=target, slot=slot, out=out).run(args))
            except (OutOfBlock, ValueError) as exc:
                print(f"browser：{exc}", file=sys.stderr)
                return 2
            except (RuntimeError, OSError) as exc:
                print(f"browser：{exc}", file=sys.stderr)
                return 1
            return 0
        cli = _cli()
        window.attach_cli(cli, out)
        if args[0] == "open":
            args[0] = "goto"
        args = _with_output_file(args, out)
        env = {**os.environ, "PLAYWRIGHT_CLI_SESSION": session}
        os.execve(cli, [cli, f"-s={session}", *args], env)
        return 0

    @staticmethod
    def downloads(args: list[str]) -> int:
        from . import downloads

        directory = downloads.DOWNLOAD_DIR
        if not args:
            print(downloads.describe(downloads.scan(directory), directory))
            return 0
        if args[0] != "--wait" or len(args) > 2 or (len(args) == 2 and not args[1].isdigit()):
            print("browser：用法 browser downloads [--wait [秒]]", file=sys.stderr)
            return 2
        seconds = int(args[1]) if len(args) == 2 else 60
        files, waited = downloads.wait(min(seconds, 600), directory)
        still = sum(f.state == "下载中" for f in files)
        head = f"等了 {waited:.0f} 秒，还有 {still} 个在下载" if still else f"等了 {waited:.0f} 秒"
        print(f"{head}。\n{downloads.describe(files, directory)}")
        return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    return BrowserCommand(Paths()).run(args)


if __name__ == "__main__":
    sys.exit(main())
