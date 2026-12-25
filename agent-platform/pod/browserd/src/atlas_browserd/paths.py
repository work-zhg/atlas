from __future__ import annotations

import os
from pathlib import Path

__all__ = [
    "CDP_PORT",
    "DISPLAY",
    "ROOT",
    "VIEW_PORT",
    "VNC_PORT",
    "Paths",
]

CDP_PORT = int(os.environ.get("ATLAS_BROWSER_CDP_PORT", "9222"))
VNC_PORT = int(os.environ.get("ATLAS_BROWSER_VNC_PORT", "5900"))
VIEW_PORT = int(os.environ.get("ATLAS_BROWSER_VIEW_PORT", "6080"))
DISPLAY = os.environ.get("ATLAS_BROWSER_DISPLAY", ":99")
ROOT = Path(os.environ.get("ATLAS_BROWSER_DIR", "/tmp/atlas-browser"))


class Paths:
    def __init__(self, root: Path = ROOT) -> None:
        self.root = root

    @property
    def profile(self) -> Path:
        return self.root / "profile"

    @property
    def ready(self) -> Path:
        return self.root / "ready.json"

    @property
    def view_key(self) -> Path:
        return self.root / "view.key"

    @property
    def lock(self) -> Path:
        return self.root / "serve.lock"

    @property
    def pid(self) -> Path:
        return self.root / "serve.pid"

    @property
    def log(self) -> Path:
        return self.root / "daemon.log"

    @property
    def takeovers(self) -> Path:
        return self.root / "takeovers"

    @property
    def sessions(self) -> Path:
        return self.root / "sessions"

    @property
    def screens(self) -> Path:
        return self.root / "screens.json"

    @property
    def screens_lock(self) -> Path:
        return self.root / "screens.lock"

    @property
    def input_lock(self) -> Path:
        return self.root / "input.lock"

    def vnc_socket(self, slot: int) -> Path:
        return self.root / f"vnc-{slot}.sock"

    @property
    def view_tokens(self) -> Path:
        return self.root / "view-tokens"

    def ensure(self) -> None:
        for path in (self.root, self.takeovers, self.sessions):
            path.mkdir(parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
