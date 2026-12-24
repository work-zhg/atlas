"""告警配置：一条 = 指标 + 规则 + 通知路由，一起试运行、发布、回滚、留版本。

definition.py  一条配置里有什么；哪里还没填对；两版之间改了什么
compile.py     规则翻成中文、翻成 PromQL
message.py     对方收到的样子
service.py     草稿、列表、每一版、试运行
"""

from .compile import alert_expression, condition_text
from .definition import (
    Definition,
    Dimension,
    Hours,
    Level,
    Problem,
    Repeat,
    Route,
    Rule,
    Value,
    routes_for,
)
from .message import Firing, Message, compose
from .model import Config, ConfigState, ConfigVersion
from .service import ConfigService, Preview, RulePreview

__all__ = [
    "Config",
    "ConfigService",
    "ConfigState",
    "ConfigVersion",
    "Definition",
    "Dimension",
    "Firing",
    "Hours",
    "Level",
    "Message",
    "Preview",
    "Problem",
    "Repeat",
    "Route",
    "Rule",
    "RulePreview",
    "Value",
    "alert_expression",
    "compose",
    "condition_text",
    "routes_for",
]
