"""RedisKeys：本应用在 Redis 里的键（c4-model/report/code-query.html）。都以企业打头：
atlas:{服务}:t:{企业}:{用途}:…，一眼看出是谁的。取数、分析库领域生成键时都从这里取。

★ 每个键都要带过期时间：删企业不清 Redis，靠它们自己过期（ops/lifecycle.py）。"""

from __future__ import annotations

from atlas_redis import KeySpace

__all__ = ["RedisKeys"]


class RedisKeys:
    def __init__(self, service: str) -> None:
        #: 取数结果
        self.results = KeySpace(service, "q")
        #: 同一份结果只查一次的合并锁
        self.flights = KeySpace(service, "qf")
        #: 每个连接同时能查几条
        self.slots = KeySpace(service, "slot")
