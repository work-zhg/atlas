from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from atlas_opscenter.systems import SELF, SYSTEMS

ROOT = Path(__file__).resolve().parents[2]
_PAGE = re.compile(r'\{ system: "(\w+)", href: "(/[^"]*)", label: t\("[\w.]+"\)')
NAV = (ROOT / "packages/ops-ui/src/nav.ts").read_text("utf-8")
PAGES = [(m[1], m[2]) for m in _PAGE.finditer(NAV)]
SITES = sorted({system for system, _ in PAGES} - {SELF})


def _yaml(path: str) -> Any:
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


def _folder(system: str) -> Path:
    name = "opscenter-web" if system == SELF else f"{system}-ops-web"
    return ROOT / _yaml("deploy/images.yaml")["sites"][name]["path"]


def test_the_menu_is_read_in_full() -> None:
    assert len(PAGES) == NAV.count("href: ") - NAV.count("href: string")
    assert {system for system, _ in PAGES} <= {s.code for s in SYSTEMS}


@pytest.mark.parametrize(("system", "href"), PAGES)
def test_every_menu_entry_opens_a_page(system: str, href: str) -> None:
    assert (_folder(system) / f"src/app{href}/page.tsx").is_file()


@pytest.mark.parametrize("system", SITES)
def test_it_is_built_deployed_and_routed(system: str) -> None:
    page = f"{system}-ops-ui"
    env = _yaml("deploy/images.yaml")["sites"][f"{system}-ops-web"]["env"]
    assert env == {"NEXT_PUBLIC_BASE_PATH": f"/{page}", "NEXT_PUBLIC_API_BASE": "/opscenter"}
    routes = {s["name"]: s for s in _yaml("infra-platform/gateway/routes.yaml")["services"]}
    assert routes[page]["kind"] == "ui"


def test_no_site_is_left_out_of_the_menu() -> None:
    built = {
        n.removesuffix("-ops-web")
        for n in _yaml("deploy/images.yaml")["sites"]
        if n.endswith("-ops-web")
    }
    routed = {
        s["name"].removesuffix("-ops-ui")
        for s in _yaml("infra-platform/gateway/routes.yaml")["services"]
        if s["name"].endswith("-ops-ui")
    }
    assert built == routed == set(SITES)


def test_dev_ports_do_not_clash() -> None:
    sites = _yaml("deploy/images.yaml")["sites"].values()
    manifests = [json.loads((ROOT / s["path"] / "package.json").read_text("utf-8")) for s in sites]
    ports = [re.search(r"-p (\d+)$", m["scripts"]["dev"]) for m in manifests]
    assert all(ports) and len({p[1] for p in ports if p}) == len(manifests)
