"""Atlas Redis 客户端中间件（c4-model/infra-platform/design-redis.html）。

统一提供：
  · RedisRuntime / RedisConfig  —— 三路连接舱壁隔离（commands / blocking / pubsub）与生命周期
  · KeySpace                    —— 强类型键空间（服务前缀、租户隔离、Cluster hash_tag、脱敏模式）
  · RedisClient / Middleware    —— Guard / Telemetry / Resilience 可插拔拦截器链与分级容灾
  · 跨副本通知                  —— Notice（登记）、NoticeBus（发、收、等）、LocalTransport（进程内）
  · 高阶原语                    —— ScriptRegistry、StreamChannel、AtomicQuota、SharedSlots，
                                   以及经 Runtime 工厂复用的 DistributedLock
"""

from atlas_redislock import LockBusy, LockError, LockLost, RedisLock

from .client import RedisClient, TrackedPipeline
from .config import RedisConfig
from .errors import (
    CircuitOpen,
    CommandForbidden,
    PayloadTooLarge,
    RedisMiddlewareError,
    RedisUnavailable,
)
from .keyspace import KeySpace
from .middleware import (
    FAIL_OPEN_FALLBACK,
    CircuitBreaker,
    CommandContext,
    GuardMiddleware,
    NextCall,
    RedisMiddleware,
    ResilienceMiddleware,
    TelemetryMiddleware,
    TelemetrySnapshot,
)
from .notices import (
    CatchUpReason,
    LocalBroker,
    LocalTransport,
    Notice,
    NoticeBus,
    NoticeKind,
    NoticeScope,
    Signal,
    Watch,
)
from .pubsub import PubSubHub
from .quota import AtomicQuota, QuotaResult, SpendResult
from .runtime import FreshLogin, RedisRuntime
from .scripts import ScriptHandle, ScriptRegistry
from .slots import SharedSlots, Slot, SlotsFull
from .stream import StreamChannel, StreamRecord

DistributedLock = RedisLock

__all__ = [
    "FAIL_OPEN_FALLBACK",
    "AtomicQuota",
    "CatchUpReason",
    "CircuitBreaker",
    "CircuitOpen",
    "CommandContext",
    "CommandForbidden",
    "DistributedLock",
    "FreshLogin",
    "GuardMiddleware",
    "KeySpace",
    "LocalBroker",
    "LocalTransport",
    "LockBusy",
    "LockError",
    "LockLost",
    "NextCall",
    "Notice",
    "NoticeBus",
    "NoticeKind",
    "NoticeScope",
    "PayloadTooLarge",
    "PubSubHub",
    "QuotaResult",
    "RedisClient",
    "RedisConfig",
    "RedisLock",
    "RedisMiddleware",
    "RedisMiddlewareError",
    "RedisRuntime",
    "RedisUnavailable",
    "ResilienceMiddleware",
    "ScriptHandle",
    "ScriptRegistry",
    "SharedSlots",
    "Signal",
    "Slot",
    "SlotsFull",
    "SpendResult",
    "StreamChannel",
    "StreamRecord",
    "TelemetryMiddleware",
    "TelemetrySnapshot",
    "TrackedPipeline",
    "Watch",
]
