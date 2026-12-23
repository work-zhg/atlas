"""执行（c4-model/dataplatform/code-execution.html）：把一条任务从头带到尾。只在执行器进程里跑。

    开临时块 → 把数据算进去 → 检查 → 换上去

只有第二步因任务而异，做成扩展点 TaskExecutor：同步起一个 SeaTunnel Pod，加工发一条 SQL。执行器手里
没有数据，只有「Pod 叫什么、语句标签是什么」，这两样在干活之前就记进了运行表，所以挂了容易接手。
"""

from .executor import Progress, TaskExecutor, TaskFailure, Work
from .kube import KubeClient, SyncPods
from .sweep import SweepJob
from .sync import SyncExecutor
from .transform import TransformExecutor
from .worker import Worker

__all__ = [
    "KubeClient",
    "Progress",
    "SweepJob",
    "SyncExecutor",
    "SyncPods",
    "TaskExecutor",
    "TaskFailure",
    "TransformExecutor",
    "Work",
    "Worker",
]
