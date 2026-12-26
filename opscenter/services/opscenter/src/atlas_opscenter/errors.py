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
    pass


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
    status_code = 429


class Upstream(OpsError):
    status_code = 502
    public = True


CATALOG = ErrorCatalog(
    {
        "BAD_PATH": (422, "转发的路径里不能有点段、? 或 #"),
        "CODE_UNAVAILABLE": (422, "企业代码不可用：格式不正确、为保留代码或已被占用"),
        "CONFIRM_MISMATCH": (422, "企业代码不一致"),
        "MODULE_FORBIDDEN": (403, "无该模块的操作权限"),
        "NOT_ALLOWED": (403, "这个接口不能从运营中心调"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NOT_OPERATOR": (403, "未开通运营中心，请联系平台管理员"),
        "OPERATION_NOT_FOUND": (404, "操作不存在"),
        "OPERATION_RUNNING": (409, "该企业有进行中的操作，请稍后再试"),
        "PASSWORD_POLICY": (422, "密码不符合要求"),
        "PERMISSION_DENIED": (403, "缺少操作权限"),
        "SIGNUP_CLOSED": (403, "暂未开放注册新企业"),
        "SIGNUP_DAILY_FULL": (429, "今天的注册名额已满，请明天再来"),
        "SIGNUP_NOT_FOUND": (404, "没有这次注册"),
        "SIGNUP_REJECTED": (422, "注册没有成功；details.field 是表单的哪一项"),
        "SIGNUP_TENANT": (409, "自助注册的企业由管理员自行设置密码，不支持重置"),
        "SIGNUP_TOO_FREQUENT": (429, "注册操作太频繁；details 里是多久后再试"),
        "SYSTEM_NOT_FOUND": (404, "没有登记这个系统"),
        "SYSTEM_TENANT": (409, "平台企业不能停用、关闭或初始化"),
        "TENANT_ACTIVE": (409, "企业未停用"),
        "TENANT_CODE_EXISTS": (409, "企业代码已被占用"),
        "TENANT_NOT_FOUND": (404, "企业不存在"),
        "TENANT_NOT_SUSPENDED": (409, "请先停用企业，再关闭"),
        "TENANT_REJECTED": (400, "开通失败，部分系统拒绝了请求"),
        "TERMS_NOT_ACCEPTED": (422, "请先阅读并同意服务条款"),
        "UC_UNAVAILABLE": (502, "用户中心暂时不可用"),
        "UPSTREAM_REJECTED": (400, "对方系统拒绝了请求"),
        "UPSTREAM_UNAVAILABLE": (502, "对方系统暂时不可用"),
        "VALIDATION_FAILED": (422, "填的内容不对；details.field 是哪一项"),
        "VERSION_CONFLICT": (409, "内容已被他人修改，请刷新后重试"),
    }
)
