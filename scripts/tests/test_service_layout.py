"""每个后端服务的目录、说明文件的章节都一样：换一个服务看，不用重新找。

规矩写在 docs/guides/new-service.md 的「目录」「说明文件」。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVICES = sorted(p.parent for p in ROOT.glob("*/services/*/pyproject.toml"))

FILES = ("__main__.py", "settings.py", "params.py", "errors.py", "api/app.py")
#: 库里只有公共库自带的表（系统参数），没有自己的迁移脚本
NO_TABLES = {"devicegw"}

#: 先是急着用的，出了事不用往下翻；中间是这个服务自己的（接口、登记……），最后是这两节
FIRST = ["在本机跑", "配置在哪", "出事先看哪里"]
LAST = ["运维命令", "测试"]


def _headings(readme: Path) -> list[str]:
    text = re.sub(r"(?ms)^```.*?^```", "", readme.read_text(encoding="utf-8"))
    return [re.split(r"[（(]", h)[0].strip() for h in re.findall(r"(?m)^## (.+)$", text)]


def test_services_are_found() -> None:
    assert len(SERVICES) >= 14


@pytest.mark.parametrize("service", SERVICES, ids=lambda p: p.name)
def test_files_are_where_they_should_be(service: Path) -> None:
    package = service / "src" / f"atlas_{service.name}"
    missing = [f for f in FILES if not (package / f).is_file()]
    if service.name not in NO_TABLES and not (package / "migrations/versions").is_dir():
        missing.append("migrations/versions/")
    if not (service / "tests").is_dir():
        missing.append("tests/")
    assert not missing, f"{service.relative_to(ROOT)} 缺 {missing}"


@pytest.mark.parametrize("service", SERVICES, ids=lambda p: p.name)
def test_readme_has_the_same_sections(service: Path) -> None:
    readme = service / "README.md"
    assert readme.is_file(), f"{service.relative_to(ROOT)} 没有 README.md"
    headings = _headings(readme)
    assert headings[:3] == FIRST
    assert headings[-2:] == LAST
