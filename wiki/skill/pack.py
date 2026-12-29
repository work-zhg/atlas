from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "wiki/skill/package"
SHARED = ROOT / "infra-platform/libs/gitdoc/src/atlas_gitdoc"

__all__ = ["pack"]


def pack(out: Path) -> Path:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} 里已经有东西，换一个空目录")
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "py.typed")
    shutil.copytree(PACKAGE, out, ignore=skip, dirs_exist_ok=True)
    shutil.copytree(SHARED, out / "scripts/atlas_gitdoc", ignore=skip)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("用法：python wiki/skill/pack.py <空目录>")
    print(pack(Path(sys.argv[1])))
