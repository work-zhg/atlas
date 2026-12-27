from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONFIG_FILE = Path(os.environ.get("ITEST_CONFIG", "/etc/itest/config.json"))


@dataclass(frozen=True)
class Config:
    base_url: str
    db_host: str = ""
    db_port: int = 5432
    db_user: str = ""
    db_password: str = ""
    platform_tenant: str = "default"
    platform_account: str = "admin"
    platform_password: str = ""
    chat_model: str = "qwen4-35b-a3b"
    tools_url: str = ""
    tools_token: str = ""
    work_dir: str = "/work"
    chromium: str = ""
    gitea: list[dict[str, Any]] = field(default_factory=list)
    server_shell: str = ""

    @classmethod
    def load(cls, path: Path = CONFIG_FILE) -> Config:
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    @property
    def report_dir(self) -> Path:
        return Path(self.work_dir) / "report"

    def company_file(self, label: str) -> Path:
        return Path(self.work_dir) / f"company-{label}.json"
