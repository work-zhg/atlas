"""每个接入运营中心的系统都有自己的运营应用，该登记的地方没有漏。

运营中心按「系统编码」拼出地址跳过去（packages/ops-ui/src/links.ts），所以编码、站点名、页面前缀
必须对得上；漏了一处，线上才会发现是 404。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from atlas_opscenter.systems import SELF, SYSTEMS, SystemSpec

ROOT = Path(__file__).resolve().parents[2]
OTHERS = [s for s in SYSTEMS if s.code != SELF]


def _yaml(path: str) -> Any:
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


def _folder(system: SystemSpec) -> Path:
    return ROOT / _yaml("deploy/images.yaml")["sites"][f"{system.code}-ops-web"]["path"]


def _nav(system: SystemSpec) -> list[str]:
    return re.findall(r'href: "(/[^"]*)"', (_folder(system) / "src/ops.ts").read_text("utf-8"))


@pytest.mark.parametrize("system", OTHERS, ids=lambda s: s.code)
def test_it_is_built_deployed_and_routed(system: SystemSpec) -> None:
    site, page = f"{system.code}-ops-web", f"{system.code}-ops-ui"
    env = _yaml("deploy/images.yaml")["sites"][site]["env"]
    assert env == {"NEXT_PUBLIC_BASE_PATH": f"/{page}", "NEXT_PUBLIC_API_BASE": "/opscenter"}
    deployed = _yaml(f"deploy/services/{site}.yaml")
    assert (deployed["site"], deployed["path"]) == (site, f"/{page}")
    routes = {s["name"]: s for s in _yaml("infra-platform/gateway/routes.yaml")["services"]}
    assert routes[page]["kind"] == "ui"
    scripts = json.loads((_folder(system) / "package.json").read_text("utf-8"))["scripts"]
    assert scripts["dev"].endswith(f" {deployed['port']}")


@pytest.mark.parametrize("system", OTHERS, ids=lambda s: s.code)
def test_its_menu_matches_what_the_system_can_do(system: SystemSpec) -> None:
    assert f'system: "{system.code}"' in (_folder(system) / "src/ops.ts").read_text("utf-8")
    nav = _nav(system)
    for href in nav:
        assert (_folder(system) / f"src/app{href}/page.tsx").is_file(), href
    # 三个通用页：系统有这种能力才有，有就不能漏
    for capability, href in {
        "settings": "/params",
        "jobs": "/jobs",
        "capacity": "/capacity",
    }.items():
        assert (href in nav) == (capability in system.capabilities), href


def test_ports_do_not_clash() -> None:
    files = (ROOT / "deploy/services").glob("*-web.yaml")
    ports = [yaml.safe_load(f.read_text("utf-8"))["port"] for f in files]
    assert len(ports) == len(set(ports))


def test_links_between_apps_lead_to_a_page() -> None:
    """opsUrl("编码", "/路径")：写死的路径要真有这一页（换了应用，编译器查不出来）。"""
    setup = (ROOT / "opscenter/web/src/app/setup/page.tsx").read_text("utf-8")
    pages = {href for s in OTHERS if s.code in ("atlas", "modelgateway") for href in _nav(s)}
    assert set(re.findall(r'path: "(/[^"]*)"', setup)) <= pages
