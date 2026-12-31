from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog

__all__ = ["CATALOG", "Conflict", "Forbidden", "Invalid", "NotFound", "UCError", "Unauthorized"]


class UCError(AppError):
    pass


class Invalid(UCError):
    status_code = 422


class Unauthorized(UCError):
    status_code = 401


class Forbidden(UCError):
    status_code = 403


class NotFound(UCError):
    status_code = 404


class Conflict(UCError):
    status_code = 409


CATALOG = ErrorCatalog(
    {
        "ACCOUNT_EXISTS": (409, "账号已存在"),
        "ACCOUNT_LOCKED": ((401, 403), "连续输错密码，账号已锁定"),
        "ADMIN_ACTIVATED": (409, "首个管理员已经登录过或自己设了密码，不能再补发临时密码"),
        "ADMIN_UNKNOWN": (409, "这个租户不是运营中心建的，没有记首个管理员"),
        "ALREADY_BOOTSTRAPPED": (409, "已经有用户了，bootstrap 只能在首次部署时执行"),
        "APP_CODE_EXISTS": (409, "应用编码已存在"),
        "APP_CODE_INVALID": (422, "应用编码：小写字母开头，小写字母、数字、短横线，2–32 位"),
        "APP_HOME_URL_INVALID": (
            422,
            "入口地址要是 / 开头的站内路径，或 http(s):// 开头的地址",
        ),
        "APP_NAME_EXISTS": (409, "应用名称已存在"),
        "APP_NOT_ALLOWED": (403, "调用方应用不存在或已停用"),
        "APP_NOT_ENABLED": (403, "该租户未开通此应用"),
        "APP_NOT_FOUND": ((404, 422), "应用不存在"),
        "ADMIN_ROLE_FOR_ALL": (409, "应用的租户管理员角色每家企业都会得到，不能只给平台企业"),
        "BUILTIN_READONLY": (409, "内置的应用、角色不能修改"),
        "CANNOT_DISABLE_SELF": (409, "不能停用自己"),
        "CATALOG_NOT_SYNCED": (409, "内置角色还没有同步，请先执行 migrate"),
        "CROSS_APP_REFERENCE": (422, "只能用本应用的操作、菜单、角色"),
        "CSRF_FAILED": (403, "请求校验失败，请刷新页面后重试"),
        "DATA_ACL_NOT_FOUND": (404, "数据授权不存在"),
        "DATA_NOT_FOUND": (404, "数据不存在"),
        "DATA_TYPE_ACL_NOT_FOUND": (404, "数据编码授权不存在"),
        "DATA_TYPE_EXISTS": (409, "数据编码已存在，或登记在别的应用名下"),
        "DATA_TYPE_IN_USE": (409, "还有数据在用这个编码，不能删"),
        "DATA_TYPE_NOT_FOUND": (404, "数据编码不存在"),
        "DATA_TYPE_NOT_OWNED": (403, "数据编码不属于调用方应用"),
        "DATA_TYPE_READ_ONLY": (403, "名单里的应用只能查权限，登记和修改由数据所属的应用来做"),
        "DEPTH_EXCEEDED": (422, "部门的层级太深"),
        "DEPT_NAME_EXISTS": (409, "同一上级下已有同名部门"),
        "DEPT_NOT_EMPTY": (409, "部门下还有子部门或成员"),
        "DEPT_NOT_FOUND": ((404, 422), "部门不存在"),
        "DIGITAL_EMPLOYEE_NOT_FOUND": (404, "数字员工不存在"),
        "DIGITAL_NOT_ALLOWED": (
            422,
            "数字员工不进组织树、不当负责人、不给用户中心的角色",
        ),
        "DIGITAL_READONLY": (409, "数字员工由创建它的应用管理，用户中心里不能改"),
        "EMAIL_EXISTS": (409, "邮箱已被其他用户使用"),
        "GRANT_NOT_FOUND": (404, "授权不存在"),
        "LAST_DATA_OWNER": (409, "至少保留一名可用的 Owner"),
        "LAST_SUPER_ADMIN": (409, "该操作会导致没有可用的超级管理员"),
        "LEADER_DISABLED": (422, "不能把已停用的用户设为负责人"),
        "LEADER_NOT_IN_DEPT": (422, "负责人必须是本部门或其下级部门的成员"),
        "LEVEL_INVALID": (422, "权限级别只能是 READ / WRITE / OWNER"),
        "LOGIN_FAILED": (401, "企业代码、账号或密码错误"),
        "MENU_CODE_EXISTS": (409, "菜单编码已存在"),
        "MENU_DEPTH_EXCEEDED": (422, "菜单的层级太深"),
        "MENU_HAS_CHILDREN": (409, "目录下还有菜单，请先删除或移走"),
        "MENU_NOT_FOUND": (404, "菜单不存在"),
        "MENU_PARENT_INVALID": (422, "上级菜单不对：要是本应用的目录，且不是自己的下级"),
        "MENU_PATH_EXISTS": (409, "路由已被其他菜单使用"),
        "MISSING_CALLER_APP": (401, "缺少调用方应用（X-Caller-App）"),
        "MISSING_TENANT": (400, "缺少租户上下文（X-Tenant-Id）"),
        "MOVE_INTO_SUBTREE": (422, "不能移动到自己或自己的下级部门下"),
        "NOT_DATA_OWNER": (403, "只有 Owner 可以修改这条数据的授权"),
        "NOT_DATA_TYPE_OWNER": (403, "只有该编码的 Owner 或权限管理员可以修改"),
        "NOT_LOGGED_IN": (401, "没有登录、登录已失效，或账号已停用"),
        "NOT_SOURCE_APP": (403, "只有创建它的应用可以修改这个数字员工"),
        "OLD_PASSWORD_WRONG": (422, "当前密码错误"),
        "OPERATION_NOT_FOUND": (404, "操作不存在"),
        "OP_CODE_EXISTS": (409, "该应用已有相同操作码"),
        "OP_CODE_INVALID": (422, "操作码格式：资源:动作（小写字母、数字、下划线）"),
        "OPS_NOT_ALLOWED": ((401, 403), "不是运营中心的请求，或没有启用运营接口"),
        "OWNER_DISABLED": (422, "负责人已停用"),
        "OWNER_NOT_FOUND": (422, "负责人不存在"),
        "OWNER_NOT_HUMAN": (422, "负责人必须是人"),
        "OWNER_OUT_OF_SCOPE": (422, "负责人不在本应用的可访问范围内"),
        "OWNER_REQUIRED": ((403, 422), "改已有授权要由 Owner 来改；第一次授权里要有一条 OWNER"),
        "PASSWORD_CHANGE_REQUIRED": (403, "请先修改密码"),
        "PASSWORD_POLICY": (422, "新密码不符合要求"),
        "PERMISSION_DENIED": (403, "缺少操作权限，或没有这条数据的权限"),
        "PHONE_NOT_ALLOWED": (403, "这个应用不能取员工的手机号（系统参数 open.phone_apps）"),
        "POSITION_CODE_EXISTS": (409, "岗位编码已存在"),
        "POSITION_IN_USE": (409, "岗位还有授权，要先撤销"),
        "POSITION_NAME_EXISTS": (409, "岗位名称已存在"),
        "POSITION_NOT_FOUND": (404, "岗位不存在"),
        "REFRESH_INVALID": (401, "刷新令牌过期或失效，要重新登录"),
        "REFRESH_REUSED": (401, "用过的刷新令牌又来了一次，可能被盗，整个会话作废"),
        "ROLE_CODE_EXISTS": (409, "角色编码已存在"),
        "ROLE_NAME_EXISTS": (409, "同一应用下已有同名角色"),
        "ROLE_NOT_FOUND": ((404, 422), "角色不存在"),
        "ROOT_EXISTS": (409, "根部门已存在"),
        "ROOT_IMMUTABLE": (409, "根部门不能移动、不能删除"),
        "SHARED_ROLE_READONLY": (403, "应用内置角色由运营中心维护，可以复制为本租户的角色后再修改"),
        "SUBJECT_NOT_FOUND": (422, "授权的对象（用户或部门）不存在"),
        "SUPER_ADMIN_ONLY": (403, "动超级管理员的，自己也得是超级管理员"),
        "SYSTEM_ONLY_APP": (409, "这个应用只能开给系统租户"),
        "SYSTEM_ONLY_OPERATION": (403, "这个操作只给平台企业用"),
        "SYSTEM_TENANT": (409, "系统租户不能停用、关闭"),
        "SYSTEM_TENANT_EXISTS": (409, "已经有系统租户了"),
        "SYSTEM_TENANT_UNUSABLE": (409, "停用了或设了到期时间的企业不能当系统租户"),
        "TARGET_NOT_FOUND": (422, "岗位或角色不存在"),
        "TEMP_PASSWORD_EXPIRED": (403, "临时密码已过期，请联系管理员重置"),
        "PLATFORM_APP_READONLY": (409, "平台自带的应用不能停用、改编码、删操作码"),
        "TENANT_ACTIVE": (409, "只能删除已停用的租户：先停用"),
        "TENANT_CLOSED": (409, "企业已关闭，不能再改"),
        "TENANT_CODE_EXISTS": (409, "企业代码已存在"),
        "TENANT_DISABLED": ((401, 403), "企业已停用或已到期"),
        "TENANT_NOT_FOUND": ((400, 404), "企业不存在"),
        "TENANT_QUOTA_EXCEEDED": (409, "已达到企业的人员上限"),
        "TENANT_REQUIRED": (401, "请填写企业代码"),
        "TENANT_UUID_CONFLICT": (409, "这个租户 uuid 已被别的企业代码使用"),
        "TOKEN_EXPIRED": (401, "访问令牌已过期"),
        "TOKEN_INVALID": (401, "访问令牌无效"),
        "USER_DISABLED": ((403, 409, 422), "用户已停用"),
        "USER_NOT_FOUND": (404, "用户不存在"),
        "VALIDATION_FAILED": (422, "填的内容不对；details.field 是哪一项"),
        "VERSION_CONFLICT": (409, "已被他人修改，刷新后重试"),
    }
)
