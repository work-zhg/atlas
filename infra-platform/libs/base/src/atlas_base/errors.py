from __future__ import annotations

from typing import Any

__all__ = ["SYSTEM_BUSY", "AppError"]

#: 用户处理不了的失败，一律这么说；是哪里坏了只进日志
SYSTEM_BUSY = "系统忙不过来了，请稍后再试"


class AppError(Exception):
    """业务里抛的「有名字的错误」，由服务底座翻译成统一的响应 {code, message, details, request_id}。

    code     给程序看：大写，前端按它决定怎么做；和文字、状态码无关
    message  给人看：能改的说清楚怎么改
    details  结构化的细节（哪个字段、还剩多少）

    各服务继承它，保留自己的构造方式，只要求这四个属性。
    """

    status_code: int = 400
    code: str = "INVALID"
    message: str = ""
    #: 5xx 的说明默认不给用户看（换成 SYSTEM_BUSY、原文进日志）；说的是用户该怎么办的，置为 True
    public: bool = False
    #: 告诉调用方几秒后再试（Retry-After）；0 = 不写
    retry_after_s: int = 0

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details: dict[str, Any] = details
