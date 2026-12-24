"""领域错误。怎么翻译成响应见 atlas_servicekit.errors；这个服务会回哪些错误码登记在最后的 CATALOG。

★ run 失败的原因（事件流里的 error.kind，小写）是另一套：engine 的 EngineError、装配期的
  CapabilityUnavailable。它们在请求里抛出来时，由 api/errors.py 换成大写的错误码。
"""

from __future__ import annotations

from typing import Any, ClassVar

from atlas_base import SYSTEM_BUSY
from atlas_base import AppError as BaseAppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES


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
    """没有登录 / 会话失效 / 账号停用。原因只写日志，不告诉调用方（权限设计 §7.5）。"""

    status_code = 401
    code = "UNAUTHORIZED"


class Forbidden(AppError):
    """操作码不够，或对已可见的对象级别不够。不涉及「对象是否存在」时才用（否则用 404）。"""

    status_code = 403
    code = "FORBIDDEN"


class CredentialDeniedError(Forbidden):
    """会话选的凭据档案不存在，或调用者无权使用（c4-model/agent/code-credentials.html）。"""

    code = "CREDENTIAL_DENIED"


class Conflict(AppError):
    status_code = 409
    code = "CONFLICT"


class SlugTaken(Conflict):
    code = "SLUG_TAKEN"


class BadRequest(AppError):
    status_code = 400
    code = "BAD_REQUEST"


class ThreadLocked(Conflict):
    code = "THREAD_LOCKED"


class DraftConflict(Conflict):
    """智能体编辑器载入后，别人存过草稿或发布了（details：rev 最新的编辑版本、by 谁改的）。"""

    code = "DRAFT_CONFLICT"


class InvalidReference(AppError):
    """spec 引用了不存在 / 不可用的技能或 MCP 工具（保存时校验）。"""

    status_code = 400
    code = "INVALID_REFERENCE"


class InvalidApprovalMode(AppError):
    """审批模式不在智能体允许的范围里（doc/native-approval-mode-design.html）。"""

    status_code = 400
    code = "INVALID_APPROVAL_MODE"


class InvalidModelChoice(AppError):
    """对话里选的模型用不了：CLI 智能体不支持在对话里换模型。"""

    status_code = 400
    code = "INVALID_MODEL_CHOICE"


class InvalidAnswers(AppError):
    """ask_user_question 的答案和问题对不上（doc/ask-user-question-design.html）。"""

    status_code = 400
    code = "INVALID_ANSWERS"


class DependencyUnavailable(AppError):
    """保存时要查的依赖（技能应用）暂时不可用。"""

    status_code = 503
    code = "DEPENDENCY_UNAVAILABLE"


class BadCursor(AppError):
    status_code = 400
    code = "INVALID_CURSOR"


class InvalidPairingCode(AppError):
    code = "INVALID_CODE"


class CapabilityUnavailable(RuntimeError):
    """装配期前提不满足：勾了某项能力，但它此刻装不上（缺工具、缺凭据、未开启……）。

    ★ 标记类，不是 AppError —— 它不发生在请求里，而是在 run 装配时。
      NativeRuntime 捕获它产出 run.failed，**消息原样给用户看**，所以子类的
      消息必须面向用户、说清原因，且不能带凭据真值。
      其余异常（真正的 bug）不给用户看细节，只报「执行器内部错误」。

    继承 RuntimeError 是为了兼容：子类原本都是 RuntimeError，既有的
    except 行为不变。

    ★ system_fault 的子类（依赖的服务连不上、回了错误）例外：用户处理不了，只说「系统忙」，
      原文由调用方记日志（user_message）。
    """

    kind = "capability_unavailable"
    #: True = 依赖的服务出了故障（不是配置或授权的问题）：用户处理不了
    system_fault: ClassVar[bool] = False

    @property
    def user_message(self) -> str:
        """给用户看的说法。"""
        return SYSTEM_BUSY if self.system_fault else str(self)


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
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
        "THREAD_LOCKED": (409, "这个会话正在跑"),
        "UC_ERROR": ((400, 403, 404, 409, 422), "用户中心拒绝了，见 message"),
        "UC_NOT_CONFIGURED": (503, "没有接入用户中心"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "UPLOAD_TOO_LARGE": (413, "上传的文件太大"),
        "WORKSPACE_IN_USE": (409, "工作目录正在被会话使用"),
    }
)
