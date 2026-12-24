"""任务运行（c4-model/dataplatform/code-runs.html）：一次运行的一生。

运行表同时就是任务队列：调度把一条运行从「等上游」改成「排队」，执行器从「排队」里领。领取带租约和
尝试号，执行器挂了别人能接手，活过来的旧执行器记不进结果。
"""

from .model import (
    FailureKind,
    Lease,
    NewRun,
    Outcome,
    PriorAttempt,
    RunAttempt,
    RunStatus,
    Standing,
    TaskRun,
)
from .policy import RetryPolicy
from .queue import LeaseLost, RunQueue

__all__ = [
    "FailureKind",
    "Lease",
    "LeaseLost",
    "NewRun",
    "Outcome",
    "PriorAttempt",
    "RetryPolicy",
    "RunAttempt",
    "RunQueue",
    "RunStatus",
    "Standing",
    "TaskRun",
]
