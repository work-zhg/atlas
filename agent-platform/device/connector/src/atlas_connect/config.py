from __future__ import annotations

import fnmatch
import os
import tomllib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from atlas_base.context import current_locale

from .i18n import t
from .launch import SessionOpen

__all__ = ["MODE_ORDER", "BrowserSettings", "CliCommand", "LocalPolicy", "Paths", "Rejection"]

MODE_ORDER = ("auto", "acceptEdits", "default", "plan")
PLATFORM_MODE = {"auto": "auto", "accept_edits": "acceptEdits", "manual": "default", "plan": "plan"}
MODE_NAMES = {
    "auto": t("mode.auto"),
    "acceptEdits": t("mode.acceptEdits"),
    "default": t("mode.default"),
    "plan": t("mode.plan"),
}

BASE_ENV = (
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "SHELL",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TERM",
    "TZ",
    "TMPDIR",
    "SSH_AUTH_SOCK",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
    "XDG_CONFIG_HOME",
    "XDG_CACHE_HOME",
    "XDG_DATA_HOME",
    "NVM_DIR",
)


def default_toml() -> str:
    files = resources.files("atlas_connect") / "policies"
    return (files / f"{current_locale()}.toml").read_text(encoding="utf-8")


@dataclass(frozen=True)
class Paths:
    home: Path

    @classmethod
    def default(cls) -> Paths:
        raw = os.environ.get("ATLAS_CONNECT_HOME")
        return cls(Path(raw).expanduser() if raw else Path.home() / ".atlas")

    @property
    def config(self) -> Path:
        return self.home / "connect.toml"

    @property
    def device(self) -> Path:
        return self.home / "device.json"

    @property
    def audit(self) -> Path:
        return self.home / "audit.log"

    @property
    def run(self) -> Path:
        return self.home / "run"

    @property
    def socket(self) -> Path:
        return self.run / "connect.sock"

    @property
    def browser(self) -> Path:
        return self.home / "browser"

    @property
    def bin(self) -> Path:
        return self.home / "bin"

    def ensure(self) -> None:
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.run.mkdir(mode=0o700, exist_ok=True)


@dataclass(frozen=True)
class CliCommand:
    command: tuple[str, ...]
    install: str = ""


@dataclass(frozen=True)
class BrowserSettings:
    remote_view: bool = True
    idle_stop_s: float = 900.0
    display: str = ":87"
    cdp_port: int = 19222
    slots: int = 4
    chromium: str = ""

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> BrowserSettings:
        return cls(
            remote_view=bool(raw.get("remote_view", True)),
            idle_stop_s=float(raw.get("idle_stop_s", 900)),
            display=str(raw.get("display", ":87")),
            cdp_port=int(raw.get("cdp_port", 19222)),
            slots=max(1, int(raw.get("slots", 4))),
            chromium=str(raw.get("chromium", "")),
        )


@dataclass(frozen=True)
class Rejection:
    reason: str
    message: str


@dataclass(frozen=True)
class LocalPolicy:
    allowed_roots: tuple[str, ...] = ("~/atlas-projects",)
    max_mode: str = "auto"
    max_sessions: int = 3
    remote_files: bool = True
    deny: tuple[str, ...] = ("*.pem", "*.key", "id_rsa*")
    idle_stop_s: float = 1800.0
    env_allow: tuple[str, ...] = ()
    browser: BrowserSettings = field(default_factory=BrowserSettings)
    clis: dict[str, CliCommand] = field(
        default_factory=lambda: {
            "claude-code": CliCommand(
                ("claude-agent-acp",), "npm i -g @agentclientprotocol/claude-agent-acp"
            ),
            "codex": CliCommand(("codex-acp",), "npm i -g @zed-industries/codex-acp"),
        }
    )

    @classmethod
    def load(cls, path: Path) -> LocalPolicy:
        if not path.exists():
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_text(default_toml(), encoding="utf-8")
        return cls.parse(tomllib.loads(path.read_text(encoding="utf-8")))

    @classmethod
    def parse(cls, data: dict[str, Any]) -> LocalPolicy:
        p = data.get("policy") or {}
        clis = {
            name: CliCommand(tuple(conf.get("command") or ()), str(conf.get("install") or ""))
            for name, conf in (data.get("cli") or {}).items()
            if conf.get("command")
        }
        max_mode = str(p.get("max_mode", "auto"))
        if max_mode not in MODE_ORDER:
            raise ValueError(t("config.badMode", modes=" / ".join(MODE_ORDER), mode=max_mode))
        return cls(
            allowed_roots=tuple(p.get("allowed_roots") or ()),
            max_mode=max_mode,
            max_sessions=int(p.get("max_sessions", 3)),
            remote_files=bool(p.get("remote_files", True)),
            deny=tuple(p.get("deny") or ()),
            idle_stop_s=float(p.get("idle_stop_s", 1800)),
            env_allow=tuple(p.get("env_allow") or ()),
            browser=BrowserSettings.parse(data.get("browser") or {}),
            clis=clis,
        )

    def roots(self) -> list[Path]:
        return [Path(r).expanduser().resolve() for r in self.allowed_roots]

    def within_roots(self, path: Path) -> bool:
        real = path.resolve()
        return any(real == root or real.is_relative_to(root) for root in self.roots())

    def denied(self, name: str) -> bool:
        return any(fnmatch.fnmatch(name, pattern) for pattern in self.deny)

    def mode_allowed(self, mode_id: str | None) -> bool:
        if mode_id is None:
            return True
        if mode_id not in MODE_ORDER:
            return False
        return MODE_ORDER.index(mode_id) >= MODE_ORDER.index(self.max_mode)

    def mode_rejection(self, mode_id: str | None) -> Rejection | None:
        if self.mode_allowed(mode_id):
            return None
        asked = MODE_NAMES.get(mode_id or "", mode_id)
        return Rejection(
            "mode_too_high",
            t("mode.tooHigh", asked=asked, most=MODE_NAMES[self.max_mode]),
        )

    def check_open(self, launch: SessionOpen, *, running: int) -> Rejection | None:
        cli_type = launch.cli_type
        if cli_type not in self.clis:
            return Rejection(
                "cli_not_configured",
                t("cli.notConfigured", cli=cli_type),
            )
        mode = launch.mode
        rejected = self.mode_rejection(PLATFORM_MODE.get(mode, mode) if mode is not None else None)
        if rejected is not None:
            return rejected
        if running >= self.max_sessions:
            return Rejection(
                "too_many_sessions",
                t("session.tooMany", count=self.max_sessions),
            )
        return None

    def summary(self) -> dict[str, Any]:
        return {
            "allowed_roots": list(self.allowed_roots),
            "max_mode": self.max_mode,
            "max_sessions": self.max_sessions,
            "remote_files": self.remote_files,
            "deny": list(self.deny),
        }
