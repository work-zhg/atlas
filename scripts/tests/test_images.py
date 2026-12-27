from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from images import Images  # noqa: E402

SERVICES = set(Images(ROOT).spec["services"])
SITES = set(Images(ROOT).spec["sites"])


@pytest.fixture(scope="module")
def tags() -> dict[str, str]:
    return {name: image.tag for name, image in Images(ROOT).all.items()}


@pytest.fixture
def changed(tags: dict[str, str], tmp_path: Path) -> Callable[[str, str], set[str]]:
    def change(file: str, extra: str) -> set[str]:
        copy = tmp_path / "repo"
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        )
        for name in listed.stdout.decode().split("\0"):
            if name and (ROOT / name).is_file():
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, copy / name, follow_symlinks=False)
        subprocess.run(["git", "init", "-q"], cwd=copy, check=True)
        path = copy / file
        path.parent.mkdir(parents=True, exist_ok=True)
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        path.write_text(text + extra, encoding="utf-8")
        return {n for n, image in Images(copy).all.items() if image.tag != tags[n]}

    return change


@pytest.mark.parametrize(
    ("file", "moves"),
    [
        ("report/services/report/src/atlas_report/__init__.py", {"report"}),
        ("report/services/report/src/atlas_report/brand_new.py", {"report"}),
        (
            "infra-platform/libs/servicekit/src/atlas_servicekit/__init__.py",
            SERVICES - {"accounts"},
        ),
        ("report/web/src/app/layout.tsx", {"report-web", "pages"}),
        ("packages/ui/src/index.ts", SITES | {"pages"}),
        ("packages/api-types/src/agent.d.ts", set()),
        ("docker/pages/nginx.conf", {"pages"}),
        ("website/index.html", {"pages"}),
        ("report/services/report/tests/test_brand_new.py", set()),
        ("report/services/report/README.md", set()),
        ("deploy/services/report.yaml", set()),
        ("README.md", set()),
    ],
)
def test_only_what_uses_it_moves(
    changed: Callable[[str, str], set[str]], file: str, moves: set[str]
) -> None:
    assert changed(file, "\n") == moves


def test_every_service_and_site_has_an_image(tags: dict[str, str]) -> None:
    deployed = {p.stem for p in (ROOT / "deploy/services").glob("*.yaml")}
    assert deployed == SERVICES | {"pages"}
    assert set(tags) == SERVICES | SITES | {"python", "pages"}


def test_every_site_goes_into_the_web_server(tmp_path: Path) -> None:
    images = Images(ROOT)
    images.prepare(images.all["pages"], tmp_path / "context")
    lines = (tmp_path / "context/Dockerfile").read_text(encoding="utf-8").splitlines()
    copied = [line for line in lines if line.startswith("COPY --link --from=")]
    assert copied == [
        f"COPY --link --from={images.reference(images.all[name])} / /"
        for name in images.spec["sites"]
    ]


@pytest.mark.parametrize("name", ["python", "report", "agent", "report-web", "pages"])
def test_what_is_built_is_what_was_counted(name: str, tmp_path: Path) -> None:
    images = Images(ROOT)
    image = images.all[name]
    images.prepare(image, tmp_path / "context")
    sent = {str(p.relative_to(tmp_path / "context")) for p in _files(tmp_path / "context")}
    generated = {"Dockerfile", "requirements.txt", "manifests/pnpm-lock.yaml"}
    assert sent - generated == {*image.files, *image.texts}
    pins = [p for p in image.inputs if p.startswith("package ")]
    assert pins or name == "pages", "没有算进第三方依赖：升级了依赖，标签也不会变"
    listed = tmp_path / "context/requirements.txt"
    if listed.is_file():
        lines = listed.read_text(encoding="utf-8").splitlines()
        wanted = {line.split(";")[0].split("\\")[0].strip() for line in lines if "==" in line}
        assert wanted <= {p.removeprefix("package ") for p in pins}
        assert all("--hash=" in block for block in "\n".join(lines).split("\n\n") if block)


def _files(folder: Path) -> list[Path]:
    return [p for p in folder.rglob("*") if p.is_symlink() or p.is_file()]
