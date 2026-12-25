from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from enum import StrEnum
from uuid import UUID

__all__ = ["SystemReason", "TenantScope", "TenantViolation"]

logger = logging.getLogger(__name__)


class SystemReason(StrEnum):
    SWEEP = "sweep"
    OPS = "ops"
    CREDENTIAL = "credential"


class TenantViolation(RuntimeError):
    MISSING = "missing"
    CROSS_TENANT = "cross_tenant"

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


_scope: ContextVar[UUID | SystemReason | None] = ContextVar("atlas_tenant_scope", default=None)


class TenantScope:
    @staticmethod
    def current() -> UUID | None:
        value = _scope.get()
        return value if isinstance(value, UUID) else None

    @staticmethod
    def system_reason() -> SystemReason | None:
        value = _scope.get()
        return value if isinstance(value, SystemReason) else None

    @staticmethod
    def require() -> UUID:
        value = _scope.get()
        if not isinstance(value, UUID):
            raise TenantViolation(
                TenantViolation.MISSING, "这里需要租户上下文，但当前不在任何租户里"
            )
        return value

    @staticmethod
    @contextmanager
    def enter(tenant_uuid: UUID) -> Iterator[UUID]:
        if not isinstance(tenant_uuid, UUID):
            raise TypeError(f"租户必须是 UUID，收到 {type(tenant_uuid).__name__}")
        token = _scope.set(tenant_uuid)
        try:
            yield tenant_uuid
        finally:
            _scope.reset(token)

    @staticmethod
    @contextmanager
    def system(reason: SystemReason) -> Iterator[None]:
        if not isinstance(reason, SystemReason):
            raise TypeError("进入系统范围必须给出 SystemReason")
        logger.debug("进入系统范围：%s", reason)
        token = _scope.set(reason)
        try:
            yield
        finally:
            _scope.reset(token)

    @staticmethod
    @contextmanager
    def isolated() -> Iterator[None]:
        token = _scope.set(None)
        try:
            yield
        finally:
            _scope.reset(token)

    @staticmethod
    def bind(tenant_uuid: UUID) -> None:
        if not isinstance(tenant_uuid, UUID):
            raise TypeError(f"租户必须是 UUID，收到 {type(tenant_uuid).__name__}")
        _scope.set(tenant_uuid)


def raw_scope() -> UUID | SystemReason | None:
    return _scope.get()
