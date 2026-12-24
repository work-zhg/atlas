"""值对象 ServiceKind：服务类型决定工具从哪来、谁能改。"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from ..errors import Invalid

__all__ = ["Effect", "GrpcStream", "ServiceKind"]

#: 工具的副作用，对应 MCP 工具注解（read = readOnlyHint，destructive = destructiveHint）
type Effect = Literal["read", "write", "destructive"]
type GrpcStream = Literal["unary", "server", "client", "bidi"]


class ServiceKind(StrEnum):
    MCP = "mcp"  # 全部从上游拉、定期刷新，只能停用
    REST = "rest"  # 从 OpenAPI 挑选或手工添加，管理员能编辑
    GRPC = "grpc"  # 从反射或描述文件挑选，管理员能编辑

    @classmethod
    def parse(cls, value: str) -> ServiceKind:
        try:
            return cls(value)
        except ValueError:
            raise Invalid(f"不支持的服务类型 {value}") from None
