from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["SessionOpen"]


@dataclass(frozen=True)
class SessionOpen:
    thread: str
    cli_type: str = ""
    project_dir: str = ""
    create_dir: bool = False
    mode: str | None = None
    model_env: dict[str, Any] | None = None
    browser: dict[str, Any] | None = None

    @classmethod
    def of(cls, head: dict[str, Any]) -> SessionOpen:
        mode, browser = head.get("mode"), head.get("browser")
        return cls(
            thread=str(head.get("thread") or ""),
            cli_type=str(head.get("cli_type") or ""),
            project_dir=str(head.get("project_dir") or ""),
            create_dir=bool(head.get("create_dir")),
            mode=mode if isinstance(mode, str) else None,
            model_env=head.get("model_env") or None,
            browser=browser if isinstance(browser, dict) else None,
        )
