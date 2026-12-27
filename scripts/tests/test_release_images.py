from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import release_images  # noqa: E402

WORKFLOWS = ROOT / ".github/workflows"


def _triggers(name: str) -> dict[str, dict[str, object]]:
    return yaml.load((WORKFLOWS / name).read_text(encoding="utf-8"), yaml.BaseLoader)["on"]


def test_the_tag_it_pushes_starts_the_build() -> None:
    [tag] = _triggers("run-images.yml")["push"]["tags"]
    assert f"refs/tags/{tag}" == release_images.START
    assert "gh workflow run images.yml" in (WORKFLOWS / "run-images.yml").read_text("utf-8")


def test_images_are_built_only_by_naming_the_checked_commit() -> None:
    [trigger] = _triggers("images.yml").items()
    assert trigger[0] == "workflow_dispatch"
    assert trigger[1]["inputs"]["commit"]["required"] == "true"


def test_ci_checks_the_same_things() -> None:
    script = re.compile(r"scripts/(check_\w+|itest_cases|config_files|api_types|run_tests)\b")
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    commands = [*release_images.CHECKS.values(), "uv run python scripts/run_tests.py"]
    here = set()
    for command in commands:
        for target in re.findall(r"make ([\w-]+)", command):
            [recipe] = re.findall(rf"^{target}: *;(.+)$", makefile, re.M)
            here |= set(script.findall(recipe))
        here |= set(script.findall(command))
    assert here == set(script.findall((WORKFLOWS / "ci.yml").read_text(encoding="utf-8")))
