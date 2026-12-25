from __future__ import annotations

import re
from pathlib import Path

from atlas_agent.api.v1.previews import SANDBOX
from atlas_agent.credentials.kinds.rules import guess_secret
from atlas_engine.contracts.tool_names import CHART_TOOL
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from atlas_usercenter.catalog.codes import HOME_URL_RE

_ROOT = Path(__file__).resolve().parents[2]


def _ts(path: str, pattern: str) -> str:
    found = re.search(pattern, (_ROOT / path).read_text("utf-8"))
    assert found, f"{path} 里没有找到 {pattern}"
    return found.group(1)


def test_preview_sandbox() -> None:
    web = _ts("agent-platform/web/src/features/files/renderers.tsx", r'const SANDBOX = "([^"]+)"')
    assert web == SANDBOX
    assert "allow-same-origin" not in SANDBOX


def test_names_that_look_secret() -> None:
    web = re.compile(
        _ts("agent-platform/web/src/features/credentials/kinds.ts", r"SECRET_NAME = /(.+)/;")
    )
    for name in ("GH_TOKEN", "DB_PASSWORD", "MY_KEY", "KEYBOARD", "PATH", "AWS_CREDENTIALS_FILE"):
        assert bool(web.search(name)) == guess_secret(name), name


def test_app_entry_address() -> None:
    web = _ts("usercenter/web/src/lib/format.ts", r"HOME_URL_RULE = \{ pattern: /(.+)/, message")
    assert web.replace(r"\/", "/") == HOME_URL_RE.pattern


def test_chart_tool_name() -> None:
    web = _ts("agent-platform/web/src/features/editor/spec-defaults.ts", r'CHART_TOOL = "(\w+)"')
    assert web == CHART_TOOL


def test_step_icons_exist_on_both_clients() -> None:
    used = {v.icon for v in TOOL_REGISTRY.step_views().values()}
    web = _ts("packages/ui/src/icon.tsx", r"(?s)const PATHS = \{(.+?)\n\} as const")
    app = _ts("agent-platform/mobile/src/components/ui.tsx", r"(?s)const I = \{(.+?)\n\} as const")
    for client in (web, app):
        assert used - set(re.findall(r"(?m)^  (\w+):", client)) == set()
