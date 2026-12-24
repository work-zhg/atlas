"""前端为了就地提示、直接设到标签上，抄了几个后端的常量：两份必须一字不差。

这里只比一行就能写完的常量。成套的规则（指标公式、流程依赖）两边跑同一份用例，见 report/testdata、
teamflow/testdata。
"""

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
    """前端文件里那个常量的值；找不到说明改了名字，这条用例也要跟着改。"""
    found = re.search(pattern, (_ROOT / path).read_text("utf-8"))
    assert found, f"{path} 里没有找到 {pattern}"
    return found.group(1)


def test_preview_sandbox() -> None:
    """★ 安全设置：预览的 HTML 是模型写的，不能给 allow-same-origin。"""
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
    # JS 的正则字面量里 / 要写成 \/（字符组里的不用），去掉以后和 Python 的写法一样
    assert web.replace(r"\/", "/") == HOME_URL_RE.pattern


def test_chart_tool_name() -> None:
    web = _ts("agent-platform/web/src/features/editor/spec-defaults.ts", r'CHART_TOOL = "(\w+)"')
    assert web == CHART_TOOL


def test_step_icons_exist_on_both_clients() -> None:
    """工具的图标名由后端给，网页和手机 App 各有一套图标：漏了一个，那一步就没有图标。"""
    used = {v.icon for v in TOOL_REGISTRY.step_views().values()}
    web = _ts("packages/ui/src/icon.tsx", r"(?s)const PATHS = \{(.+?)\n\} as const")
    app = _ts("agent-platform/mobile/src/components/ui.tsx", r"(?s)const I = \{(.+?)\n\} as const")
    for client in (web, app):
        assert used - set(re.findall(r"(?m)^  (\w+):", client)) == set()
