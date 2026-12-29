from __future__ import annotations

from enum import StrEnum
from typing import Literal

from ..errors import Invalid
from ..i18n import t

__all__ = ["Effect", "GrpcStream", "ServiceKind"]

type Effect = Literal["read", "write", "destructive"]
type GrpcStream = Literal["unary", "server", "client", "bidi"]


class ServiceKind(StrEnum):
    MCP = "mcp"
    REST = "rest"
    GRPC = "grpc"

    @classmethod
    def parse(cls, value: str) -> ServiceKind:
        try:
            return cls(value)
        except ValueError:
            raise Invalid(t("service.badKind", value=value)) from None
