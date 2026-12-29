from __future__ import annotations

from typing import Any

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES

__all__ = [
    "CATALOG",
    "CodeRepoError",
    "Conflict",
    "Forbidden",
    "InstanceFailed",
    "Invalid",
    "NotFound",
    "NotSupported",
    "Unauthorized",
    "Unavailable",
]


class CodeRepoError(AppError):
    pass


class Invalid(CodeRepoError):
    status_code = 422


class Unauthorized(CodeRepoError):
    status_code = 401


class Forbidden(CodeRepoError):
    status_code = 403


class NotFound(CodeRepoError):
    status_code = 404


class Conflict(CodeRepoError):
    status_code = 409


class NotSupported(Conflict):
    def __init__(self, message: str, **details: Any) -> None:
        super().__init__("NOT_SUPPORTED", message, **details)


class Unavailable(CodeRepoError):
    status_code = 503


class InstanceFailed(Unavailable):
    public = True


CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "ACCOUNT_DISABLED": (401, "账号已停用"),
        "ACCOUNT_EXISTS": (409, "这个成员在实例上已经有账号"),
        "ACCOUNT_NOT_FOUND": (404, "没有这条账号对应"),
        "ACCOUNT_NOT_LINKED": (409, "还在等对方接受邀请，账号没关联上"),
        "ADDRESS_BLOCKED": (422, "实例的地址在平台内部网络里，不许连；放行要改系统参数"),
        "APP_FORBIDDEN": (403, "没有使用「代码仓库」的权限"),
        "BAD_SIGNATURE": (401, "推送通知的签名不对"),
        "BAD_GITHUB_KEY": (422, "GitHub App 的私钥不是 PEM 格式的 RSA 私钥"),
        "BAD_GITHUB_URL": (422, "GitHub 实例的地址要写到组织：https://github.com/{组织}"),
        "BAD_URL": (422, "实例地址要以 http:// 或 https:// 开头"),
        "BAD_USERNAME": (422, "定不出合法的用户名：请手动填写"),
        "BLOCK_REJECTED": (409, "代码平台不让停用这个用户"),
        "COMMIT_NOT_FOUND": (404, "仓库里没有这次提交，历史可能被改写过"),
        "COMMIT_TOO_LARGE": (422, "一次提交的内容太大"),
        "EMAIL_TAKEN": (409, "代码平台上已经有用这个邮箱的账号，要关联已有的"),
        "EXPIRY_IN_PAST": (422, "到期日要在今天之后"),
        "EXPIRY_UNSUPPORTED": (422, "这类代码平台的成员不能设到期日"),
        "FILE_NOT_FOUND": (404, "这次提交里没有这个文件"),
        "FILE_STALE": (409, "文件已经被别人改过，要按最新的重做"),
        "FILE_TOO_LARGE": (422, "用 Git LFS 存的文件太大"),
        "GITHUB_APP_REQUIRED": (422, "GitHub 实例要填 App id 和安装号"),
        "GITHUB_INSTALLATION_NOT_FOUND": (404, "GitHub 上没有这个 App 安装：检查安装号"),
        "GITLAB_COM_UNSUPPORTED": (
            422,
            "只接自建 GitLab：GitLab.com 不能用接口建用户、加公钥",
        ),
        "ACCOUNT_LINKED": (409, "这个账号已经关联了成员"),
        "INSTANCE_EXISTS": (409, "这个地址已经接入过了"),
        "INSTANCE_LEVEL_FORBIDDEN": (403, "对这个实例（或全部实例）的数据权限不够"),
        "INSTANCE_NOT_FOUND": (404, "没有这个实例"),
        "INSTANCE_NOT_USABLE": (422, "填的令牌连得上，但权限不够用；details 里是检查结果"),
        "INSTANCE_NOT_WRITABLE": (409, "实例连接失败，暂时不能操作"),
        "INSTANCE_RATE_LIMITED": (503, "代码平台限流了，稍后再试"),
        "INSTANCE_REJECTED": (422, "代码平台拒绝了这次操作"),
        "INSTANCE_UNAUTHORIZED": (503, "代码平台不认本系统的令牌，要实例管理员更新"),
        "INSTANCE_UNREACHABLE": (503, "连不上代码平台"),
        "INTERNAL_ONLY": (403, "内部接口，只收指定应用的调用"),
        "INVALID_PATH": (422, "文件路径不合法"),
        "INVALID_PUBLIC_KEY": (422, "公钥格式不对，或代码平台不接受"),
        "KEY_TAKEN": (409, "这把公钥已经挂在别的账号上"),
        "KMS_REJECTED": (503, "密钥管理服务加不了密，或解不开实例的凭据"),
        "KMS_UNAVAILABLE": (503, "密钥管理服务暂时连不上"),
        "LARGE_FILE_BROKEN": (422, "收到的大文件和说好的大小、校验值对不上"),
        "MAIL_DOMAIN_REQUIRED": (422, "实例设置里没填数字员工的邮箱域名"),
        "NAME_REQUIRED": (422, "名称不能为空"),
        "NOT_DIRECT_MEMBER": (409, "他的权限是继承或共享来的，要到来源的群组、团队上改"),
        "NOT_FOUND_ON_INSTANCE": (404, "代码平台上没有这个对象"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NOT_REPO_OWNER": (403, "只有仓库的 Owner 能接入它"),
        "NOT_SUPPORTED": (409, "这类代码平台做不到这件事"),
        "NO_ROOM": (409, "企业在平台 Git 服务上的空间用完了"),
        "NO_ACCOUNT": (409, "成员在这个实例上还没有账号"),
        "NO_EMAIL": (422, "成员在用户中心没有邮箱，建不了账号"),
        "ORG_TAKEN": (409, "平台 Gitea 上建不了企业的组织：名字都被占用了"),
        "PLATFORM_GIT_OFF": (409, "没有配置平台提供的 Gitea，不能开通 Git 账号"),
        "PLATFORM_GIT_PREPARING": (409, "平台 Git 服务还在给这家企业准备，稍后再试"),
        "PREFIX_REQUIRED": (422, "数字员工的用户名前缀不能为空（如 atlas-）"),
        "PRIVATE_KEY_REJECTED": (422, "贴的是私钥，不是公钥"),
        "PROJECT_FORBIDDEN": (403, "你不是这个项目的成员，也没有这个实例的只读权限"),
        "PROJECT_MANAGE_FORBIDDEN": (403, "管项目成员要实例读写权限，或者自己在项目上的角色够高"),
        "PUSH_INVALID": (422, "看不懂这条推送通知"),
        "REMOTE_ACCOUNT_TAKEN": (409, "这个账号已经关联给了别人"),
        "REMOTE_USER_NOT_FOUND": (404, "代码平台上没有这个用户"),
        "REPO_KEY_TAKEN": (409, "这个编号已经登记了另一个仓库"),
        "REPO_NAME_TAKEN": (409, "仓库名和加了数字后缀的都被占用了"),
        "REPO_NOT_FOUND": (404, "没有登记过这个仓库"),
        "REPO_TOO_LARGE": (422, "仓库里的文件太多，读不了目录"),
        "REPO_USED": (409, "这个仓库已经被使用"),
        "ROLE_NOT_GRANTABLE": (422, "这个角色不能授"),
        "ROLE_TOO_HIGH": (403, "授出的角色不能高于自己的"),
        "SECRET_REQUIRED": (422, "要填管理员令牌（GitHub 是 App 私钥）"),
        "SELF_CREATE_FORBIDDEN": (403, "人的代码仓库账号要找代码仓库管理员创建（或关联已有账号）"),
        "SUBJECTS_REQUIRED": (422, "要选至少一个成员"),
        "SUBJECT_FORBIDDEN": (403, "不能替这个成员操作"),
        "SUBJECT_INACTIVE": (422, "成员已离职，不能再给他账号"),
        "SUBJECT_NOT_FOUND": (404, "用户中心里没有这个成员"),
        "TARGET_ROLE_TOO_HIGH": (403, "他的角色比你高，你不能改他"),
        "TENANT_MISMATCH": (401, "请求头里的租户和用户所属的不一致"),
        "UC_NOT_FOUND": (404, "用户中心里没有这个对象"),
        "UC_REGISTER_FAILED": (400, "在用户中心登记这个实例失败"),
        "UC_REJECTED": (400, "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "UNKNOWN_ROLE": (422, "代码平台没有这个角色"),
        "UNSUPPORTED_KEY_TYPE": (422, "不认识的公钥类型"),
        "USERNAME_REQUIRED": (422, "要填对方在实例上的用户名"),
        "USERNAME_TAKEN": (409, "用户名已被占用，要手动填一个"),
    }
)
