"""领域错误。API 层统一翻译为 `{code, message, details, request_id}`（和用户中心同一种格式）。"""

from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog

__all__ = [
    "CATALOG",
    "Conflict",
    "Forbidden",
    "Invalid",
    "NotFound",
    "OpsError",
    "TooMany",
    "Unauthorized",
    "Upstream",
]


class OpsError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


class Invalid(OpsError):
    status_code = 422


class Unauthorized(OpsError):
    status_code = 401


class Forbidden(OpsError):
    status_code = 403


class NotFound(OpsError):
    status_code = 404


class Conflict(OpsError):
    status_code = 409


class TooMany(OpsError):
    """太频繁（自助注册的限频、每天封顶）。details 里带 retry_after（秒）。"""

    status_code = 429


class Upstream(OpsError):
    """业务系统调不通（连不上、超时、5xx）。

    ★ 原因照实说：看的人是运营人员，哪个系统坏了正是他要知道的。
    """

    status_code = 502
    public = True


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        "BAD_PATH": (422, "转发的路径里不能有点段、? 或 #"),
        "CODE_UNAVAILABLE": (422, "企业代码不能用：格式不对、是保留的，或已被占用"),
        "CONFIRM_MISMATCH": (422, "企业代码输得不对"),
        "MODULE_FORBIDDEN": (403, "在这个运营模块的权限不够"),
        "NOT_ALLOWED": (403, "这个接口不能从运营中心调"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NOT_OPERATOR": (403, "你还没有开通运营中心（只有系统租户的人能用）"),
        "OPERATION_NOT_FOUND": (404, "操作不存在"),
        "OPERATION_RUNNING": (409, "这个租户还有进行中的操作，等它做完再来"),
        "PASSWORD_POLICY": (422, "密码不符合要求"),
        "PERMISSION_DENIED": (403, "缺少操作权限"),
        "SIGNUP_CLOSED": (403, "暂未开放注册新企业"),
        "SIGNUP_DAILY_FULL": (429, "今天的注册名额已满，请明天再来"),
        "SIGNUP_NOT_FOUND": (404, "没有这次注册"),
        "SIGNUP_REJECTED": (422, "注册没有成功；details.field 是表单的哪一项"),
        "SIGNUP_TENANT": (409, "自助注册的企业不补发临时密码：首个管理员的密码是他自己设的"),
        "SIGNUP_TOO_FREQUENT": (429, "注册操作太频繁；details 里是多久后再试"),
        "SYSTEM_NOT_FOUND": (404, "没有登记这个系统"),
        "SYSTEM_TENANT": (409, "系统租户不能停用、关闭，也不做初始化"),
        "TENANT_ACTIVE": (409, "这个租户没有停用"),
        "TENANT_CODE_EXISTS": (409, "企业代码已被占用，换一个"),
        "TENANT_NOT_FOUND": (404, "租户不存在"),
        "TENANT_NOT_SUSPENDED": (409, "只能关闭已停用的租户：先停用"),
        "TENANT_REJECTED": (400, "有系统不同意开通这个企业"),
        "TERMS_NOT_ACCEPTED": (422, "请先阅读并同意服务条款"),
        "UC_UNAVAILABLE": (502, "用户中心暂时不可用"),
        "UPSTREAM_REJECTED": (400, "对方系统拒绝了请求"),
        "UPSTREAM_UNAVAILABLE": (502, "对方系统暂时不可用"),
        "VALIDATION_FAILED": (422, "填的内容不对；details.field 是哪一项"),
        "VERSION_CONFLICT": (409, "已经被别人改过，刷新后再改"),
    }
)
