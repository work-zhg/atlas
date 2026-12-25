from __future__ import annotations

import subprocess
import sys

FORBIDDEN = (
    "atlas_agent",
    "atlas_engine",
    "sqlalchemy",
    "fastapi",
    "redis",
    "langchain",
    "langgraph",
    "boto3",
)


def test_bridge_package_is_a_leaf() -> None:
    code = (
        "import sys, atlas_bridge.app, atlas_bridge.__main__;"
        f"bad=[m for m in {FORBIDDEN!r} if m in sys.modules];"
        "print(','.join(bad))"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "", f"atlas_bridge 泄漏了不该有的依赖：{proc.stdout.strip()}"
