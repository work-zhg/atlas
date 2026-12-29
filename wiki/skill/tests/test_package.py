from __future__ import annotations

import runpy
from pathlib import Path

from atlas_skill.check.package import Limits
from atlas_skill.check.service import PackageCheck

PACK = Path(__file__).resolve().parents[1] / "pack.py"


def test_the_skill_market_accepts_the_package(tmp_path: Path) -> None:
    out = runpy.run_path(str(PACK))["pack"](tmp_path / "wiki")
    package = PackageCheck.load_dir(out, Limits(5 * 1024 * 1024, 200, 1024 * 1024))
    parsed = PackageCheck.parse(package, description_max=1024)
    assert parsed.slug == "wiki" and parsed.has_scripts
    assert all("执行外部命令" in hit for hit in PackageCheck.content_scan(package).hits)
