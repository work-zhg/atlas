"""应用目录里各种编码、地址的格式。编码一律不可改：都写在应用代码里。"""

from __future__ import annotations

import re

from ..common import require_text
from ..errors import Invalid

__all__ = [
    "MENU_CODE_RE",
    "MENU_PATH_RE",
    "app_code",
    "data_code",
    "describe",
    "home_url",
    "op_code",
    "op_text",
    "role_code",
]


OP_CODE_RE = re.compile(r"^[a-z][a-z0-9_]*:[a-z][a-z0-9_]*$")
#: 应用编码（内网请求头 X-Caller-App 的取值）
APP_CODE_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
#: 入口地址：同源绝对路径（不是 // 开头的协议相对地址）或 http(s) 完整地址 —— 挡住 javascript: 之类
HOME_URL_RE = re.compile(r"^(/(?![/\\])\S*|https?://\S+)$")
MENU_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
MENU_PATH_RE = re.compile(r"^/[\w\-/]*$")
ROLE_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,31}$")
DATA_CODE_RE = re.compile(r"^[A-Z][A-Za-z0-9]{1,31}$")


def op_text(module: str, name: str) -> tuple[str, str]:
    return require_text(module, "module", "模块", 32), require_text(name, "name", "操作名称", 64)


def op_code(code: str | None) -> str:
    code = (code or "").strip()
    if not OP_CODE_RE.match(code) or len(code) > 64:
        raise Invalid(
            "OP_CODE_INVALID", "操作码格式：资源:动作（小写字母、数字、下划线）", field="code"
        )
    return code


def role_code(code: str | None) -> str:
    code = (code or "").strip()
    if not ROLE_CODE_RE.match(code):
        raise Invalid(
            "VALIDATION_FAILED",
            "编码格式：大写字母开头，大写字母、数字、下划线，2–32 位",
            field="code",
        )
    return code


def data_code(code: str | None) -> str:
    code = (code or "").strip()
    if not DATA_CODE_RE.match(code):
        raise Invalid(
            "VALIDATION_FAILED", "数据编码格式：大写字母开头，字母和数字，2–32 位", field="code"
        )
    return code


def app_code(code: str | None) -> str | None:
    code = (code or "").strip() or None
    if code is not None and not APP_CODE_RE.match(code):
        raise Invalid(
            "APP_CODE_INVALID",
            "应用编码：小写字母开头，小写字母、数字、短横线，2–32 位",
            field="code",
        )
    return code


def home_url(url: str | None) -> str | None:
    url = (url or "").strip() or None
    if url is not None and (len(url) > 500 or not HOME_URL_RE.match(url)):
        raise Invalid(
            "APP_HOME_URL_INVALID",
            "入口地址：以 / 开头的站内路径，或 http(s):// 开头的完整地址",
            field="home_url",
        )
    return url


def describe(text: str | None) -> str | None:
    return (text or "").strip()[:200] or None
