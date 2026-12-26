from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES

__all__ = [
    "CATALOG",
    "Conflict",
    "Forbidden",
    "Invalid",
    "MessageError",
    "NotFound",
    "Unauthorized",
    "Unavailable",
]


class MessageError(AppError):
    pass


class Invalid(MessageError):
    status_code = 422


class Unauthorized(MessageError):
    status_code = 401


class Forbidden(MessageError):
    status_code = 403


class NotFound(MessageError):
    status_code = 404


class Conflict(MessageError):
    status_code = 409


class Unavailable(MessageError):
    status_code = 503

    def __init__(self, code: str, message: str, *, public: bool = False) -> None:
        super().__init__(code, message)
        self.public = public


CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "ACCOUNT_DISABLED": (401, "账号已停用"),
        "ACCOUNT_NOT_LINKED": (404, "这个渠道还没有验证过"),
        "APP_FORBIDDEN": (403, "没有使用「消息服务」的权限"),
        "BOT_EXISTS": (409, "这个机器人已经添加过；一个机器人只能用在一处"),
        "BOT_NOT_READY": (409, "机器人停用了或者凭据失效"),
        "BOT_NOT_FOUND": (404, "没有这个机器人"),
        "CHANNEL_UNAVAILABLE": (503, "渠道暂时连不上，稍后再试"),
        "CHANNEL_UNKNOWN": (422, "没有这个渠道"),
        "CHAT_NOT_FOUND": (404, "没有这个会话"),
        "CREDENTIAL_FIELD_REQUIRED": (422, "凭据没有填全；details.field 是哪一项"),
        "CREDENTIAL_REJECTED": (422, "渠道不认这份凭据"),
        "CREDENTIAL_OTHER_BOT": (422, "换的凭据是另一个机器人的"),
        "CONTENT_CLEARED": (409, "消息内容过了保留期，不能重发"),
        "KMS_UNAVAILABLE": (503, "密钥管理服务暂时连不上"),
        "MANAGER_ONLY": (403, "只有有「消息管理」权限的人能做"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NOTHING_TO_RESEND": (409, "没有要重发的"),
        "NOTHING_TO_SETTLE": (409, "发送结果已经明确"),
        "RECORD_NOT_FOUND": (404, "没有这条消息记录"),
        "SYSTEM_ONLY": (403, "只有接入的系统能调"),
        "TENANT_MISMATCH": (401, "请求头里的企业和用户所属的不一致"),
        "TENANT_REQUIRED": (401, "没有说明是哪个企业"),
        "UC_NOT_FOUND": (404, "用户中心里没有这个人"),
        "UC_REJECTED": (400, "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
    }
)
