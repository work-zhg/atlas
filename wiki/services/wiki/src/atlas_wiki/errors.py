from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES

__all__ = [
    "CATALOG",
    "Conflict",
    "Forbidden",
    "Invalid",
    "NotFound",
    "Unauthorized",
    "Unavailable",
    "WikiError",
]


class WikiError(AppError):
    pass


class Invalid(WikiError):
    status_code = 422


class Unauthorized(WikiError):
    status_code = 401


class Forbidden(WikiError):
    status_code = 403


class NotFound(WikiError):
    status_code = 404


class Conflict(WikiError):
    status_code = 409


class Unavailable(WikiError):
    status_code = 503
    public = True


CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "ACCOUNT_DISABLED": (401, "账号已停用"),
        "APP_FORBIDDEN": (403, "没有使用 Wiki 的权限"),
        "CREATE_FORBIDDEN": (403, "没有新建 Wiki 项目的权限（操作码 project:create）"),
        "COMMIT_NOT_FOUND": (404, "项目里没有这次修改"),
        "CURSOR_INVALID": (422, "翻页的位置不对"),
        "FILE_EXISTS": (409, "已有同名文件"),
        "FILE_NAME_INVALID": (422, "文件名不能用"),
        "FILE_NOT_FOUND": (404, "项目里没有这个文件，可能改名或删除了"),
        "FILE_STALE": (409, "文件已经被别人改过，要按最新的重做"),
        "FILE_TOO_LARGE": (422, "文件超过上限"),
        "FILE_TYPE_CHANGED": (422, "新版本的扩展名和原来的不一样"),
        "FIRST_COMMIT": (409, "项目的第一次提交不能撤销"),
        "GIT_ACCESS_PENDING": (409, "本机拉取的权限还没有同步到 Git"),
        "GIT_ACCOUNT_MISSING": (409, "没能在代码仓库里开通账号，message 是原因"),
        "GIT_UNAVAILABLE": (503, "Git 服务或代码仓库服务连不上"),
        "HOME_FIXED": (409, "首页不能重命名、删除"),
        "INTERNAL_ONLY": (403, "内部接口，只收指定应用的调用"),
        "LAST_OWNER": (409, "项目至少要有一个 Owner"),
        "MEMBER_NOT_FOUND": (404, "没有这条成员授权，可能已经移除了"),
        "NAME_REQUIRED": (422, "项目名称不能为空"),
        "NOTHING_TO_REVERT": (409, "这次修改的内容已经恢复"),
        "NOT_EDITABLE": (409, "现在不能修改这个项目，details.reason 是原因"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NOT_REPO_OWNER": (403, "只有仓库的 Owner 能接入它"),
        "OWNER_ONLY": (403, "只有项目的 Owner 能做"),
        "PREVIEW_DOWN": (503, "预览服务暂不可用，稍后再试"),
        "PREVIEW_NOT_READY": (404, "预览还没有生成，先取一次预览"),
        "PROJECT_BUSY": (409, "项目正在保存别的修改，稍后重试"),
        "PROJECT_NOT_FOUND": (404, "没有这个项目，或者没有权限查看"),
        "PROJECT_NOT_MISSING": (409, "仓库还在，不能移除项目；要停用就归档"),
        "PROJECT_NOT_READY": (409, "项目还没创建好"),
        "PROJECT_TOO_LARGE": (422, "仓库里的文件太多，不能当 Wiki 项目打开"),
        "REPO_MISSING": (409, "仓库不存在或没有权限访问"),
        "REPO_REJECTED": (422, "代码仓库拒绝了这次操作"),
        "REPO_USED": (409, "仓库已经被别的项目使用"),
        "REPO_VISIBLE_TO_ALL": (409, "仓库对全部登录用户可见，不能作为私有项目"),
        "REVERT_BLOCKED": (
            409,
            "之后已有涉及相同内容的修改，details.blocked_by 是要先撤销的那几次",
        ),
        "TENANT_MISMATCH": (401, "请求头里的企业和用户所属的不一致"),
        "UC_NOT_FOUND": (404, "用户中心里没有这个对象"),
        "UC_REJECTED": (422, "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "UPLOAD_COUNT": (422, "一次上传的文件数不对"),
        "UPLOAD_NOT_FOUND": (404, "上传的临时文件已经过期"),
        "UPLOAD_TWICE": (422, "同一个文件选了两次"),
    }
)
