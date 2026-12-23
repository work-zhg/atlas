"""SessionOpen：设备网关开会话流时给的启动参数（c4-model/agent/connector/code-connector-session.html）。

只在要拉起 bridge 时用；bridge 已经在跑就直接接上。启动什么命令不在这里：由本机配置按 cli_type 取。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["SessionOpen"]


@dataclass(frozen=True)
class SessionOpen:
    thread: str
    cli_type: str = ""
    project_dir: str = ""
    #: 项目目录不在就建（默认目录）
    create_dir: bool = False
    #: 智能体要求的权限模式（平台的名字）
    mode: str | None = None
    #: 平台的模型：网关地址、会话令牌、模型名；None = 用电脑上 CLI 自己的登录
    model_env: dict[str, Any] | None = None
    #: 开了浏览器：窗口归哪个会话、画面在哪个对话那一块
    browser: dict[str, Any] | None = None

    @classmethod
    def of(cls, head: dict[str, Any]) -> SessionOpen:
        mode, browser = head.get("mode"), head.get("browser")
        return cls(
            thread=str(head.get("thread") or ""),
            cli_type=str(head.get("cli_type") or ""),
            project_dir=str(head.get("project_dir") or ""),
            create_dir=bool(head.get("create_dir")),
            mode=mode if isinstance(mode, str) else None,
            model_env=head.get("model_env") or None,
            browser=browser if isinstance(browser, dict) else None,
        )
