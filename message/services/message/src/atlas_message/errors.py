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
        "ACCOUNT_NOT_LINKED": (404, "该渠道账号尚未验证"),
        "APP_FORBIDDEN": (403, "未开通消息服务"),
        "BOT_EXISTS": (409, "机器人已存在，一个机器人只能创建一次"),
        "BOT_NAME_REQUIRED": (422, "没有填机器人名称"),
        "BOT_NOT_READY": (409, "机器人已停用或凭据失效"),
        "BOT_NOT_FOUND": (404, "机器人不存在"),
        "CHANNEL_UNAVAILABLE": (503, "渠道暂时无法访问，请稍后重试"),
        "CHANNEL_UNKNOWN": (422, "渠道不存在"),
        "CHAT_NOT_FOUND": (404, "会话不存在"),
        "CREDENTIAL_FIELD_REQUIRED": (422, "凭据填写不完整，details.field 为缺少的字段"),
        "CREDENTIAL_REJECTED": (422, "凭据验证失败"),
        "CREDENTIAL_OTHER_BOT": (422, "凭据属于另一个机器人"),
        "CONTENT_CLEARED": (409, "消息内容已过保留期，无法重新发送"),
        "KMS_UNAVAILABLE": (503, "密钥管理服务暂时无法访问"),
        "MANAGER_ONLY": (403, "需要「消息管理」权限"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NOTHING_TO_RESEND": (409, "没有需要重新发送的内容"),
        "NOTHING_TO_SETTLE": (409, "发送结果已经明确"),
        "NOTICE_TARGET_WRONG": (422, "群机器人不能指定接收人，其他机器人必须指定"),
        "RECORD_NOT_FOUND": (404, "消息记录不存在"),
        "SYSTEM_UNKNOWN": (422, "所属应用不存在"),
        "SYSTEM_ONLY": (403, "只有接入的系统能调"),
        "TENANT_MISMATCH": (401, "请求头里的企业和用户所属的不一致"),
        "TENANT_REQUIRED": (401, "没有说明是哪个企业"),
        "UC_NOT_FOUND": (404, "用户不存在"),
        "UC_REJECTED": (400, "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
    }
)
