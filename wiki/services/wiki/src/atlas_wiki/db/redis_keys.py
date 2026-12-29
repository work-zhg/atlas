from __future__ import annotations

from atlas_redis import KeySpace

__all__ = ["RedisKeys"]


class RedisKeys:
    def __init__(self, service: str) -> None:
        self.locks = KeySpace(service, "lock")
        self.slots = KeySpace(service, "slot")
