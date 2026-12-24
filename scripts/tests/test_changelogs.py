"""装到使用者那边的两样（手机 App、本机连接器）：版本号只有一个值，改了就要写变更记录。"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOBILE = ROOT / "agent-platform/mobile"
CONNECTOR = ROOT / "agent-platform/device/connector"


def _latest(changelog: Path) -> str:
    found = re.search(r"(?m)^## (\d+\.\d+\.\d+)", changelog.read_text(encoding="utf-8"))
    assert found, f"{changelog} 里一个版本都没有"
    return found[1]


def test_mobile() -> None:
    app = json.loads((MOBILE / "app.json").read_text(encoding="utf-8"))["expo"]["version"]
    package = json.loads((MOBILE / "package.json").read_text(encoding="utf-8"))["version"]
    assert app == package == _latest(MOBILE / "CHANGELOG.md")


def test_connector() -> None:
    project = tomllib.loads((CONNECTOR / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    init = (CONNECTOR / "src/atlas_connect/__init__.py").read_text(encoding="utf-8")
    assert f'__version__ = "{project["version"]}"' in init
    assert project["version"] == _latest(CONNECTOR / "CHANGELOG.md")
