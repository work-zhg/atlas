from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

KERNEL = Path(__file__).resolve().parents[3] / "libs/engine/src/atlas_engine/kernel"


def test_kernel_imports() -> None:
    from atlas_engine import kernel

    assert getattr(kernel, "__all__", None)


def test_entry_points_used_by_atlas_import() -> None:
    from atlas_engine.kernel.middleware.filesystem import FilesystemMiddleware
    from atlas_engine.kernel.middleware.subagents import SubAgentMiddleware
    from atlas_engine.runtime.assemble import GraphBuilder

    assert all(
        callable(x) or isinstance(x, type)
        for x in (
            GraphBuilder.build,
            GraphBuilder.compile,
            FilesystemMiddleware,
            SubAgentMiddleware,
        )
    )


def test_namespace_rewrite_is_complete() -> None:
    pattern = re.compile(r"^\s*(from|import)\s+deepagents\b")
    offenders = [
        f"{path.relative_to(KERNEL)}:{i}"
        for path in KERNEL.rglob("*.py")
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not offenders, f"仍有未改写的绝对导入: {offenders[:10]}"


def test_no_third_party_deepagents_installed() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import deepagents"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0, "环境里存在同名第三方包，会与 kernel 混淆"


@pytest.mark.parametrize("module", ["langchain_google_genai", "av"])
def test_optional_deps_remain_absent(module: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0, f"{module} 意外存在 —— 依赖清单与预期不符"
