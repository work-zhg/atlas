"""RedisKeys：本应用在 Redis 里的键（c4-model/report/code-ops.html）。都以企业打头：
atlas:{服务}:t:{企业}:{用途}:…，删企业按一个前缀就能清干净。取数、分析库领域生成键时都从这里取。"""

from __future__ import annotations

from uuid import UUID

from atlas_redis import KeySpace

__all__ = ["RedisKeys"]


class RedisKeys:
    def __init__(self, service: str) -> None:
        self._service = service
        #: 取数结果
        self.results = KeySpace(service, "q")
        #: 同一份结果只查一次的合并锁
        self.flights = KeySpace(service, "qf")
        #: 每个连接同时能查几条
        self.slots = KeySpace(service, "slot")

    def tenant_prefix(self, tenant_uuid: UUID) -> str:
        return f"atlas:{self._service}:t:{tenant_uuid}:"

    @property
    def pattern(self) -> str:
        """指标里用的键形状。"""
        return f"atlas:{self._service}:t:*"
