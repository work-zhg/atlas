"""领域错误。怎么翻译成响应见 atlas_servicekit.errors；会回哪些错误码登记在最后的 CATALOG。

★ 不分原因的两种（不许用、解不开）原因只进审计：分开说等于告诉试探的人试对了哪一步。
"""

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
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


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
    """依赖不可用（用户中心连不上、审计写不进去）。"""

    status_code = 503


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        "AUDIT_FAILED": (503, "审计写不进去，这次请求不做"),
        "BAD_MANIFEST": (422, "密钥清单的格式不对"),
        "CONFIRM_MISMATCH": (422, "输入的编码和这把密钥对不上"),
        "DECRYPT_FAILED": (400, "解不开：密文头或正文被改过、格式不对（不分原因）"),
        "DESTROY_DAYS": (422, "销毁前要等的天数超出范围"),
        "GATEWAY_CANNOT_CRYPT": (403, "经 API 网关来的请求不能加解密"),
        "INVALID_CALLER": ((403, 422), "调用方编码格式不对"),
        "INVALID_KEY_CODE": (422, "密钥编码只能用小写字母、数字、点和连字符（最长 64）"),
        "KEY_DISABLED": (403, "整把密钥停用了"),
        "KEY_EXISTS": (409, "已经有这个编码的密钥了"),
        "KEY_LEVEL_FORBIDDEN": (403, "对这把密钥（或全部密钥）的数据权限不够"),
        "KEY_NOT_FOUND": (404, "没有这把密钥"),
        "KEY_STATE": (409, "密钥现在的状态不能这样改"),
        "MATERIAL_MISSING": (503, "这个版本的材料不见了"),
        "MATERIAL_UNWRAP_FAILED": (503, "根密钥解不开这个版本的材料"),
        "NOT_GRANTED": (403, "调用方没有被授权用这把密钥做这件事"),
        "NOT_KMS_ADMIN": (403, "没有开通密钥管理（只给系统租户里有「密钥」权限的人）"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NO_CALLER": (401, "没写调用方（请求头 X-Caller-App）"),
        "NO_CALLERS": (422, "至少写一个调用方"),
        "PERMISSION_DENIED": (403, "缺少操作权限"),
        "PRIMARY_VERSION": (409, "主版本不能停用、不能销毁，要先轮换"),
        "RESERVED_CALLER": (422, "gateway 是保留的调用方，不能加解密"),
        "ROOT_KEYRING": (500, "根密钥文件有问题"),
        "ROOT_KEY_MISSING": (503, "包这份材料的根密钥不在根密钥文件里"),
        "TOO_LARGE": (413, "明文超过 32 KB，改用数据密钥在本地加密"),
        "UC_REGISTER_FAILED": (400, "在用户中心登记这把密钥失败"),
        "UC_REJECTED": (400, "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "VERSION_NOT_FOUND": (404, "密钥没有这个版本"),
        "VERSION_UNUSABLE": (403, "密文的版本已停用、待销毁或已销毁；details.state 是哪种"),
        "VERSION_STATE": (409, "这个版本现在的状态不能这样改"),
    }
)
