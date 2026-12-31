from __future__ import annotations

from typing import Any, ClassVar

from atlas_base import SYSTEM_BUSY, said
from atlas_base import AppError as BaseAppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES

from .i18n import t


class AppError(BaseAppError):
    status_code: int = 400
    code: str = "BAD_REQUEST"

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(type(self).code, message)
        self.details = details


class NotFound(AppError):
    status_code = 404
    code = "NOT_FOUND"


class Unauthorized(AppError):
    status_code = 401
    code = "UNAUTHORIZED"


class AccountDisabled(Unauthorized):
    code = "ACCOUNT_DISABLED"

    def __init__(self) -> None:
        super().__init__(t("auth.accountDisabled"))


class Forbidden(AppError):
    status_code = 403
    code = "FORBIDDEN"


class CredentialDeniedError(Forbidden):
    code = "CREDENTIAL_DENIED"


class Conflict(AppError):
    status_code = 409
    code = "CONFLICT"


class AgentIsArchived(Conflict):
    code = "AGENT_ARCHIVED"

    def __init__(self, name: str) -> None:
        super().__init__(t("agent.archived", name=name))


class SlugTaken(Conflict):
    code = "SLUG_TAKEN"


class BadRequest(AppError):
    status_code = 400
    code = "BAD_REQUEST"


class ThreadLocked(Conflict):
    code = "THREAD_LOCKED"


class DraftConflict(Conflict):
    code = "DRAFT_CONFLICT"


class InvalidReference(AppError):
    status_code = 400
    code = "INVALID_REFERENCE"


class InvalidApprovalMode(AppError):
    status_code = 400
    code = "INVALID_APPROVAL_MODE"


class InvalidModelChoice(AppError):
    status_code = 400
    code = "INVALID_MODEL_CHOICE"


class InvalidAnswers(AppError):
    status_code = 400
    code = "INVALID_ANSWERS"


class DependencyUnavailable(AppError):
    status_code = 503
    code = "DEPENDENCY_UNAVAILABLE"


class BadCursor(AppError):
    status_code = 400
    code = "INVALID_CURSOR"


class InvalidPairingCode(AppError):
    code = "INVALID_CODE"


class CapabilityUnavailable(RuntimeError):
    kind = "capability_unavailable"
    system_fault: ClassVar[bool] = False

    @property
    def user_message(self) -> str:
        return SYSTEM_BUSY if self.system_fault else said(self)


CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "ACCOUNT_DISABLED": (401, "账号已停用，要管理员在用户中心重新启用"),
        "AGENT_ARCHIVED": (409, "智能体已归档，恢复以后才能对话"),
        "BAD_REQUEST": (400, "填的内容不对，见 message"),
        "BROWSER_DISABLED": (409, "这个部署没有开浏览器"),
        "BROWSER_NOT_RUNNING": (409, "这个会话的浏览器没在运行"),
        "CAPABILITY_UNAVAILABLE": (503, "依赖的服务（模型、MCP、知识库、技能……）暂时不可用"),
        "CODEREPO_NOT_CONNECTED": (409, "没有接入代码仓库"),
        "CODEREPO_REJECTED": (
            (400, 401, 403, 404, 409),
            "代码仓库拒绝了，它的错误码在 details.code",
        ),
        "CODEREPO_UNAVAILABLE": (503, "代码仓库暂时连不上"),
        "CONFLICT": (409, "和现在的状态或已有的内容冲突，见 message"),
        "CREDENTIAL_DENIED": (403, "选的凭据不存在，或无权使用"),
        "CREDENTIAL_NOT_FOUND": (404, "没有这条凭据"),
        "CREDENTIAL_SLOT_TAKEN": (409, "这个网站已经有一条凭据在用"),
        "DEVICE_FILES_ERROR": ((400, 403, 404, 409, 413, 502), "电脑没能给出文件，原因见 message"),
        "DEVICE_FORBIDDEN": (403, "这台电脑不是你的"),
        "DEVICE_GATEWAY_UNAVAILABLE": (503, "设备网关暂时不可用"),
        "DEVICE_OFFLINE": (409, "电脑不在线，启动连接器后恢复"),
        "DEVICE_REVOKED": (410, "这台电脑已被吊销"),
        "DRAFT_CONFLICT": (409, "别人改过草稿；details.rev 是最新的，details.by 是谁改的"),
        "FILE_TOO_LARGE": (413, "文件太大，要到电脑上直接打开"),
        "INVALID_ANSWERS": (400, "答案和问题对不上"),
        "INVALID_APPROVAL_MODE": (400, "智能体不允许这种审批模式"),
        "INVALID_CODE": (400, "配对码无效或已过期"),
        "INVALID_CREDENTIAL": (400, "凭据填得不对"),
        "INVALID_CURSOR": (400, "翻页的位置无效，从第一页重新取"),
        "INVALID_MODEL_CHOICE": (400, "这个会话不能用选的模型"),
        "INVALID_PLACEMENT": (400, "选的运行位置（电脑、目录）用不了"),
        "INVALID_PRIVATE_KEY": (400, "SSH 私钥读不出来"),
        "INVALID_REFERENCE": (400, "引用的技能或 MCP 工具不存在、不可用"),
        "INVALID_SITE": (400, "网站填得不对"),
        "INVALID_SPEC": (400, "智能体的配置不对，见 message"),
        "INVALID_TEMPLATE": (422, "沙箱模板不对"),
        "BOT_TAKEN": (409, "机器人已被其他智能体使用"),
        "BOT_UNAVAILABLE": (409, "机器人不存在、已停用或不属于这个渠道"),
        "INVALID_TASK_TIME": (400, "定时任务的运行时间不对或太频繁，见 message"),
        "MESSAGE_NOT_CONNECTED": (409, "没有接入消息服务"),
        "MESSAGE_REJECTED": (
            (400, 401, 403, 404, 409),
            "消息服务拒绝了，它的错误码在 details.code",
        ),
        "MESSAGE_UNAVAILABLE": (503, "消息服务暂时连不上"),
        "MEMORY_NOT_ENABLED": (503, "这个部署没有开记忆"),
        "NO_DEVICE_DIR": (404, "会话还没开始跑，电脑上还没有项目目录"),
        "PRIVATE_KEY_PASSPHRASE_REQUIRED": (400, "SSH 私钥有口令，要一起填"),
        "SANDBOX_NOT_RUNNING": (409, "沙箱没在运行"),
        "SITE_NOT_FOUND": (404, "没有这个网站"),
        "SLUG_TAKEN": (409, "编码已被占用"),
        "SPACE_RELEASED": (410, "应用空间已经释放"),
        "SSH_HOST_UNREACHABLE": (400, "连不上这台 SSH 主机"),
        "STREAMS_BUSY": (503, "看实时输出的连接太多，过几秒重试"),
        "TAKEOVER_UNAVAILABLE": (409, "现在不能接管浏览器"),
        "TASK_STILL_RUNNING": (409, "定时任务的上一次运行还没有结束"),
        "THREAD_LOCKED": (409, "这个会话正在跑"),
        "TOO_MANY_TASKS": (409, "启用的定时任务已经到上限"),
        "UC_ERROR": ((400, 403, 404, 409, 422), "用户中心拒绝了，见 message"),
        "UC_NOT_CONFIGURED": (503, "没有接入用户中心"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "UPLOAD_TOO_LARGE": (413, "上传的文件太大"),
        "WORKSPACE_IN_USE": (409, "工作目录正在被会话使用"),
    }
)
