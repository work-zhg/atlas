from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field

from .paths import CDP_PORT, DISPLAY, VIEW_PORT, Paths
from .screens import SLOT_H, SLOT_W, SLOTS, Slot

__all__ = ["ProcessSpec", "chromium_binary"]

VIEW_USER = "atlas"
BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome")


def chromium_binary() -> str:
    for name in (os.environ.get("ATLAS_BROWSER_CHROMIUM", ""), *BROWSERS):
        if name and (found := shutil.which(name)):
            return found
    raise FileNotFoundError(f"找不到浏览器（ATLAS_BROWSER_CHROMIUM、{'、'.join(BROWSERS)}）")


def _locale() -> str:
    return os.environ.get("ATLAS_LOCALE") or "zh-CN"


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    return default if raw is None else raw.strip() not in ("", "0", "false", "no")


@dataclass(frozen=True)
class ProcessSpec:
    paths: Paths
    view_key: str | None
    display: str = DISPLAY
    slots: int = SLOTS
    cdp_port: int = CDP_PORT
    ws_port: int = VIEW_PORT
    chromium: str = field(default_factory=chromium_binary)
    locale: str = field(default_factory=_locale)
    no_sandbox: bool = field(default_factory=lambda: _flag("ATLAS_BROWSER_NO_SANDBOX", True))
    vnc_unix: bool = field(default_factory=lambda: _flag("ATLAS_BROWSER_VNC_UNIX", False))

    @property
    def screen(self) -> str:
        return f"{SLOT_W * self.slots}x{SLOT_H}x24"

    def xvfb(self) -> list[str]:
        return ["Xvfb", self.display, "-screen", "0", self.screen, "-nolisten", "tcp", "-ac"]

    def chromium_args(self) -> list[str]:
        w, h = SLOT_W, SLOT_H
        return [
            self.chromium,
            f"--user-data-dir={self.paths.profile}",
            "--remote-debugging-address=127.0.0.1",
            f"--remote-debugging-port={self.cdp_port}",
            *(["--no-sandbox"] if self.no_sandbox else []),
            "--disable-dev-shm-usage",
            "--enable-unsafe-swiftshader",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=Translate,MediaRouter",
            "--password-store=basic",
            f"--lang={self.locale}",
            f"--window-size={w},{h}",
            "--window-position=0,0",
            "about:blank",
        ]

    def x11vnc(self, slot: Slot) -> list[str]:
        return [
            "x11vnc",
            "-display",
            self.display,
            "-clip",
            slot.clip,
            *self._vnc_listen(slot),
            "-forever",
            "-shared",
            "-nopw",
            "-quiet",
            "-noxdamage",
        ]

    def _vnc_listen(self, slot: Slot) -> list[str]:
        if self.vnc_unix:
            return ["-rfbport", "0", "-unixsock", str(self.paths.vnc_socket(slot.index))]
        return ["-rfbport", str(slot.vnc_port), "-localhost"]

    def view_tokens(self) -> str:
        return "".join(f"{s.token}: 127.0.0.1:{s.vnc_port}\n" for s in Slot.all(self.slots))

    def websockify(self) -> list[str] | None:
        if not self.view_key or self.vnc_unix:
            return None
        return [
            "websockify",
            "--auth-plugin",
            "BasicHTTPAuth",
            "--auth-source",
            f"{VIEW_USER}:{self.view_key}",
            "--token-plugin",
            "TokenFile",
            "--token-source",
            str(self.paths.view_tokens),
            f"0.0.0.0:{self.ws_port}",
        ]

    def popup_keeper(self) -> list[str]:
        return [sys.executable, "-m", "atlas_browserd", "windows", "keep"]

    def env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k != "ATLAS_BROWSER_VIEW_KEY"}
        env["DISPLAY"] = self.display
        env["LANGUAGE"] = self.locale.replace("-", "_")
        return env
