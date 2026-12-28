from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog

__all__ = [
    "CATALOG",
    "Conflict",
    "Forbidden",
    "Invalid",
    "KmsError",
    "NotFound",
    "TooLarge",
    "Unauthorized",
    "Unavailable",
]


class KmsError(AppError):
    pass


class Invalid(KmsError):
    status_code = 422


class Unauthorized(KmsError):
    status_code = 401


class Forbidden(KmsError):
    status_code = 403


class NotFound(KmsError):
    status_code = 404


class Conflict(KmsError):
    status_code = 409


class TooLarge(KmsError):
    status_code = 413


class Unavailable(KmsError):
    status_code = 503


CATALOG = ErrorCatalog(
    {
        "AUDIT_FAILED": (503, "审计写入失败，请求未执行"),
        "BAD_MANIFEST": (422, "密钥清单格式错误"),
        "CONFIRM_MISMATCH": (422, "输入的编码与密钥编码不一致"),
        "DECRYPT_FAILED": (400, "解密失败：密文格式错误、不完整或已被修改"),
        "DESTROY_DAYS": (422, "销毁等待期超出范围"),
        "GATEWAY_CANNOT_CRYPT": (403, "不支持经 API 网关加解密"),
        "INVALID_CALLER": ((403, 422), "应用编码格式错误"),
        "INVALID_KEY_CODE": (422, "密钥编码只支持小写字母、数字、点和连字符，最多 64 个字符"),
        "KEY_DISABLED": (403, "密钥已停用"),
        "KEY_EXISTS": (409, "密钥编码已存在"),
        "KEY_LEVEL_FORBIDDEN": (403, "密钥的数据权限不足"),
        "KEY_NOT_FOUND": (404, "密钥不存在"),
        "KEY_STATE": (409, "当前状态不支持该操作"),
        "MATERIAL_MISSING": (503, "密钥版本的材料丢失"),
        "MATERIAL_UNWRAP_FAILED": (503, "根密钥无法解密密钥材料"),
        "NOT_GRANTED": (403, "应用未授权该操作"),
        "NOT_KMS_ADMIN": (403, "无密钥管理权限"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NO_CALLER": (401, "缺少请求头 X-Caller-App"),
        "NO_CALLERS": (422, "请至少授权一个应用"),
        "PERMISSION_DENIED": (403, "缺少操作权限"),
        "PRIMARY_VERSION": (409, "主版本不能停用或销毁，请先轮换"),
        "RESERVED_CALLER": (422, "gateway 是保留编码"),
        "ROOT_KEYRING": (500, "根密钥文件错误"),
        "ROOT_KEY_MISSING": (503, "缺少对应的根密钥"),
        "ROOT_KEY_OUTDATED": (409, "处理请求的副本还没加载页面上显示的当前根密钥；重启完再试"),
        "TOO_LARGE": (413, "明文超过 32 KB，请使用数据密钥"),
        "UC_REGISTER_FAILED": (400, "在用户中心登记密钥失败"),
        "UC_REJECTED": (400, "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "VERSION_NOT_FOUND": (404, "密钥版本不存在"),
        "VERSION_UNUSABLE": (403, "密文的版本已停用、待销毁或已销毁；details.state 是哪种"),
        "VERSION_STATE": (409, "版本的当前状态不支持该操作"),
    }
)
