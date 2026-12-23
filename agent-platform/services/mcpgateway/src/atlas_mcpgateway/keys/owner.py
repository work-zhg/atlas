"""值对象 KeyOwner：Key 归谁。同一个归属只能有一把（mcp_api_key 的两条部分唯一索引）。"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from ..errors import Invalid

__all__ = ["KeyOwner"]

_CODE_MAX = 128


@dataclass(frozen=True)
class KeyOwner:
    """用户 Key 是持有人（用户中心 uid）；智能体 Key 是客户端类型 + 编码（Agent + 智能体 id）。"""

    key_type: str
    user_uuid: UUID | None = None
    client_type: str | None = None
    client_code: str | None = None

    @classmethod
    def user(cls, user_uuid: UUID) -> KeyOwner:
        return cls("user", user_uuid=user_uuid)

    @classmethod
    def client(cls, client_type: str, client_code: str) -> KeyOwner:
        code = client_code.strip()
        if not code or len(code) > _CODE_MAX:
            raise Invalid(f"客户端编码不能为空，且不超过 {_CODE_MAX} 个字符")
        return cls("client", client_type=client_type, client_code=code)

    def target(self) -> str:
        """审计里的标识。"""
        if self.key_type == "user":
            return f"key:user:{self.user_uuid}"
        return f"key:client:{self.client_type}:{self.client_code}"
