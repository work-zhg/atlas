"""server 侧领域错误 → HTTP 状态码。怎么翻译成响应见 atlas_servicekit.errors；接口错误体在过渡期
还带着原来的 {"error": {"kind", "message", "details"}}（api/errors.py），kind 是小写的 code。
"""

from __future__ import annotations

from typing import Any, ClassVar

from atlas_base import SYSTEM_BUSY
from atlas_base import AppError as BaseAppError


class AppError(BaseAppError):
    status_code: int = 400
    kind: str = "bad_request"

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(self.kind.upper(), message)
        self.details = details


class NotFound(AppError):
    status_code = 404
    kind = "not_found"


class Unauthorized(AppError):
    """没有登录 / 会话失效 / 账号停用。原因只写日志，不告诉调用方（权限设计 §7.5）。"""

    status_code = 401
    kind = "unauthorized"


class Forbidden(AppError):
    """操作码不够，或对已可见的对象级别不够。不涉及「对象是否存在」时才用（否则用 404）。"""

    status_code = 403
    kind = "forbidden"


class CredentialDeniedError(Forbidden):
    """会话选的凭据档案不存在，或调用者无权使用（c4-model/agent/code-credentials.html）。"""

    kind = "credential_denied"


class Conflict(AppError):
    status_code = 409
    kind = "conflict"


class SlugTaken(Conflict):
    kind = "slug_taken"


class BadRequest(AppError):
    status_code = 400
    kind = "bad_request"


class ThreadLocked(Conflict):
    kind = "thread_locked"


class DraftConflict(Conflict):
    """智能体编辑器载入后，别人存过草稿或发布了（details：rev 最新的编辑版本、by 谁改的）。"""

    kind = "draft_conflict"


class InvalidReference(AppError):
    """spec 引用了不存在 / 不可用的技能或 MCP 工具（保存时校验）。"""

    status_code = 400
    kind = "invalid_reference"


class InvalidApprovalMode(AppError):
    """审批模式不在智能体允许的范围里（doc/native-approval-mode-design.html）。"""

    status_code = 400
    kind = "invalid_approval_mode"


class InvalidModelChoice(AppError):
    """对话里选的模型用不了：CLI 智能体不支持在对话里换模型。"""

    status_code = 400
    kind = "invalid_model_choice"


class InvalidAnswers(AppError):
    """ask_user_question 的答案和问题对不上（doc/ask-user-question-design.html）。"""

    status_code = 400
    kind = "invalid_answers"


class DependencyUnavailable(AppError):
    """保存时要查的依赖（技能应用）暂时不可用。"""

    status_code = 503
    kind = "dependency_unavailable"


class BadCursor(AppError):
    status_code = 400
    kind = "invalid_cursor"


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
