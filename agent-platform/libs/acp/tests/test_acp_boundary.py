from __future__ import annotations

import subprocess
import sys

from atlas_acp.v1 import AgentCaps

FORBIDDEN = (
    "atlas_agent",
    "atlas_engine",
    "atlas_host",
    "atlas_bridge",
    "sqlalchemy",
    "fastapi",
    "redis",
    "langchain",
    "langchain_core",
    "langgraph",
    "boto3",
)


def test_acp_package_is_a_leaf() -> None:
    code = (
        "import sys, atlas_acp, atlas_acp.v1;"
        f"bad=[m for m in {FORBIDDEN!r} if m in sys.modules];"
        "print(','.join(bad))"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "", f"atlas_acp 泄漏了重依赖：{proc.stdout.strip()}"


def test_capabilities_parse_the_shape_the_real_cli_sends() -> None:
    real = {
        "promptCapabilities": {"image": True, "embeddedContext": True},
        "mcpCapabilities": {"http": True, "sse": True},
        "loadSession": True,
        "sessionCapabilities": {"fork": {}, "list": {}, "resume": {}},
    }
    caps = AgentCaps.from_raw(real)
    assert caps.load_session and caps.resume and caps.list_sessions
    assert caps.mcp_http and caps.mcp_sse
    assert not caps.close


def test_a_cli_without_resume_is_not_treated_as_resumable() -> None:
    assert not AgentCaps.from_raw({"sessionCapabilities": {"fork": {}, "list": {}}}).resume
    assert not AgentCaps.from_raw({}).resume
