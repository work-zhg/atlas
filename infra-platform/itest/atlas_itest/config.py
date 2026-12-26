from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

CONFIG_FILE = Path("/etc/itest/config.json")


@dataclass(frozen=True)
class Config:
    base_url: str
    platform_tenant: str
    platform_account: str
    platform_password: str
    company_code: str
    model_url: str
    model_control_url: str
    db_host: str
    db_port: int
    db_user: str
    db_password: str
    work_dir: str = "/work"
    chromium: str = "/usr/bin/chromium"

    @classmethod
    def load(cls, path: Path = CONFIG_FILE) -> Config:
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    @property
    def state_file(self) -> Path:
        return Path(self.work_dir) / "company.json"

    @property
    def report_dir(self) -> Path:
        return Path(self.work_dir) / "report"
