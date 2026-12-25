from __future__ import annotations

import importlib.resources
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Callable
from pathlib import Path

from .browser import BROWSERS, BrowserEnv

__all__ = ["BrowserInstaller", "InstallFailed"]

PLAYWRIGHT_CLI_VERSION = "0.1.24"
APT_PACKAGES = (
    "xvfb",
    "x11vnc",
    "xdotool",
    "xclip",
    "fonts-noto-cjk",
    "fonts-noto-color-emoji",
    "ca-certificates",
)
CHROME_DEB = "https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb"
SKILLS = ("browser", "browser-computer-use")
SKILL_MARKER = ".atlas-browserd"


class InstallFailed(Exception):
    pass


class BrowserInstaller:
    def __init__(
        self,
        env: BrowserEnv,
        *,
        browserd: str | None = None,
        system: bool = True,
        say: Callable[[str], None] | None = None,
    ) -> None:
        self._env = env
        self._browserd = browserd
        self._system = system
        self._say = say or (lambda text: print(text, flush=True))

    def install(self) -> None:
        if platform.system() != "Linux":
            raise InstallFailed("首版只支持 Linux（包括 Windows 的 WSL）：macOS 上没有虚拟屏幕")
        self._python_package()
        if self._system:
            self._system_packages()
            self._browser()
        self._playwright_cli()
        self._command()
        self._skills()

    def _system_packages(self) -> None:
        if shutil.which("apt-get") is None:
            packages = " ".join(APT_PACKAGES)
            self._say(f"! 没有 apt-get：请用系统的包管理器装 {packages}，再加 --no-system 重跑")
            return
        self._say("· 装系统包（要 sudo）：" + " ".join(APT_PACKAGES))
        _root(["apt-get", "update"])
        _root(["apt-get", "install", "-y", "--no-install-recommends", *APT_PACKAGES])

    def _browser(self) -> None:
        found = next((shutil.which(b) for b in BROWSERS if shutil.which(b)), None)
        if found:
            self._say(f"· 浏览器：用已有的 {found}")
            return
        if platform.machine() in ("x86_64", "AMD64"):
            self._say("· 装 Google Chrome")
            with tempfile.TemporaryDirectory() as tmp:
                deb = Path(tmp) / "google-chrome.deb"
                urllib.request.urlretrieve(CHROME_DEB, deb)
                os.chmod(tmp, 0o755)
                _root(["apt-get", "install", "-y", str(deb)])
            return
        self._say("· 装 chromium（Debian；Ubuntu 上的 chromium 是 snap，起不来时请自己装 Chrome）")
        _root(["apt-get", "install", "-y", "--no-install-recommends", "chromium"])

    def _python_package(self) -> None:
        installed = importlib.util.find_spec("atlas_browserd") is not None
        if self._browserd is None:
            if installed:
                self._say("· atlas-browserd：已装")
                return
            raise InstallFailed(
                "连接器的 Python 环境里没有 atlas-browserd：用 --browserd 给出它的轮子"
                "（atlas_browserd-*.whl，随连接器一起发），如 "
                "atlas-connect browser install --browserd ./atlas_browserd-0.1.0-py3-none-any.whl"
            )
        self._say(f"· 装 atlas-browserd（{self._browserd}）到连接器的 Python 环境")
        _run([sys.executable, "-m", "pip", "install", "--upgrade", self._browserd])
        importlib.invalidate_caches()

    def _playwright_cli(self) -> None:
        if shutil.which("playwright-cli"):
            self._say("· Playwright CLI：已装")
            return
        npm = shutil.which("npm")
        if npm is None:
            self._say(
                "! 没有 npm：快照方式用不了（computer use 不受影响）。装好 Node.js 后执行 "
                f"npm i -g @playwright/cli@{PLAYWRIGHT_CLI_VERSION}"
            )
            return
        self._say(f"· 装 Playwright CLI {PLAYWRIGHT_CLI_VERSION}")
        _run(
            [
                npm,
                "install",
                "--global",
                "--no-audit",
                "--no-fund",
                f"@playwright/cli@{PLAYWRIGHT_CLI_VERSION}",
            ],
            env={**os.environ, "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1"},
        )

    def _command(self) -> None:
        bin_dir = self._env.paths.bin
        bin_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        script = bin_dir / "browser"
        script.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m atlas_browserd.command "$@"\n')
        script.chmod(0o755)
        self._say(f"· browser 命令：{script}")

    def _skills(self) -> None:
        source = importlib.resources.files("atlas_browserd") / "skills"
        target_root = Path.home() / ".claude" / "skills"
        for name in SKILLS:
            target = target_root / name
            if target.exists() and not (target / SKILL_MARKER).exists():
                self._say(f"! {target} 是你自己的同名技能，没有覆盖：浏览器技能 {name} 没装上")
                continue
            target.mkdir(parents=True, exist_ok=True)
            text = (source / name / "SKILL.md").read_text(encoding="utf-8")
            (target / "SKILL.md").write_text(text, encoding="utf-8")
            (target / SKILL_MARKER).write_text("atlas-connect browser install 装的，重装时覆盖\n")
            self._say(f"· 技能 {name}：{target}")


def _root(argv: list[str]) -> None:
    prefix = [] if os.geteuid() == 0 else ["sudo"]
    _run([*prefix, *argv], env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})


def _run(argv: list[str], *, env: dict[str, str] | None = None) -> None:
    done = subprocess.run(argv, env=env, check=False)
    if done.returncode != 0:
        raise InstallFailed(f"{' '.join(argv)} 失败（退出码 {done.returncode}）")
