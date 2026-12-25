from __future__ import annotations

from atlas_redis import KeySpace

__all__ = ["RedisKeys"]


class RedisKeys:
    def __init__(self, service: str) -> None:
        self.results = KeySpace(service, "q")
        self.flights = KeySpace(service, "qf")
        self.slots = KeySpace(service, "slot")
