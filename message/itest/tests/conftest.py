from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.company import Company
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.kit import Kit
from playwright.sync_api import Page

pytest_plugins = ["atlas_itest.plugin"]

ADMIN = "甲管理员"
MANAGER = {"message": "MESSAGE_ADMIN"}
API = "/message/v1"
UI = "/message-ui"


@pytest.fixture
def kit(
    config: Config,
    companies: Any,
    api_as: Callable[[Company, str], Api],
    db: Database,
    case_id: str,
    tmp_path: Path,
) -> Kit:
    base = companies[os.environ.get("ITEST_COMPANY", "jia")]
    admin = api_as(base, ADMIN)
    copy = Company(base.id, base.code, base.name, str(tmp_path / "company.json"))
    copy.people[ADMIN] = base.people[ADMIN]
    mark = f"{case_id.replace('-', '')}{time.strftime('%H%M%S')}"
    return Kit(config, copy, admin, ADMIN, mark, db, "atlas_message")


@pytest.fixture
def ui(kit: Kit, page_as: Callable[[Company, str, str], Page]) -> Callable[[str, str], Page]:
    return lambda who, path: page_as(kit.company, who, f"{UI}{path}")
