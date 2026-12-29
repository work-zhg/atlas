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

from atlas_base.texts import localize

from .browser import BROWSERS, BrowserEnv
from .i18n import t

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
        self._print = say or (lambda text: print(text, flush=True))

    def _say(self, text: str, mark: str = "·") -> None:
        self._print(f"{mark} {localize(text)}")

    def install(self) -> None:
        if platform.system() != "Linux":
            raise InstallFailed(t("install.linuxOnly"))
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
            self._say(t("install.noApt", packages=packages), "!")
            return
        self._say(t("install.system", packages=" ".join(APT_PACKAGES)))
        _root(["apt-get", "update"])
        _root(["apt-get", "install", "-y", "--no-install-recommends", *APT_PACKAGES])

    def _browser(self) -> None:
        found = next((shutil.which(b) for b in BROWSERS if shutil.which(b)), None)
        if found:
            self._say(t("install.browserFound", path=found))
            return
        if platform.machine() in ("x86_64", "AMD64"):
            self._say(t("install.chrome"))
            with tempfile.TemporaryDirectory() as tmp:
                deb = Path(tmp) / "google-chrome.deb"
                urllib.request.urlretrieve(CHROME_DEB, deb)
                os.chmod(tmp, 0o755)
                _root(["apt-get", "install", "-y", str(deb)])
            return
        self._say(t("install.chromium"))
        _root(["apt-get", "install", "-y", "--no-install-recommends", "chromium"])

    def _python_package(self) -> None:
        installed = importlib.util.find_spec("atlas_browserd") is not None
        if self._browserd is None:
            if installed:
                self._say(t("install.browserdFound"))
                return
            raise InstallFailed(t("install.needBrowserd"))
        self._say(t("install.browserd", wheel=self._browserd))
        _run([sys.executable, "-m", "pip", "install", "--upgrade", self._browserd])
        importlib.invalidate_caches()

    def _playwright_cli(self) -> None:
        if shutil.which("playwright-cli"):
            self._say(t("install.playwrightFound"))
            return
        npm = shutil.which("npm")
        if npm is None:
            self._say(t("install.noNpm", version=PLAYWRIGHT_CLI_VERSION), "!")
            return
        self._say(t("install.playwright", version=PLAYWRIGHT_CLI_VERSION))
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
        self._say(t("install.command", path=script))

    def _skills(self) -> None:
        source = importlib.resources.files("atlas_browserd") / "skills"
        target_root = Path.home() / ".claude" / "skills"
        for name in SKILLS:
            target = target_root / name
            if target.exists() and not (target / SKILL_MARKER).exists():
                self._say(t("install.skillKept", path=target, name=name), "!")
                continue
            target.mkdir(parents=True, exist_ok=True)
            text = (source / name / "SKILL.md").read_text(encoding="utf-8")
            (target / "SKILL.md").write_text(text, encoding="utf-8")
            (target / SKILL_MARKER).write_text(localize(t("install.marker")) + "\n", "utf-8")
            self._say(t("install.skill", name=name, path=target))


def _root(argv: list[str]) -> None:
    prefix = [] if os.geteuid() == 0 else ["sudo"]
    _run([*prefix, *argv], env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})


def _run(argv: list[str], *, env: dict[str, str] | None = None) -> None:
    done = subprocess.run(argv, env=env, check=False)
    if done.returncode != 0:
        raise InstallFailed(t("install.failed", command=" ".join(argv), code=done.returncode))
