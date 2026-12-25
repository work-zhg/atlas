from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import quote, unquote
from uuid import UUID

__all__ = ["IDEMPOTENCY", "OPERATION", "OPERATOR", "OPERATOR_NAME", "OperatorStamp"]

OPERATOR = "X-Ops-Operator"
OPERATOR_NAME = "X-Ops-Operator-Name"
OPERATION = "X-Ops-Operation"
IDEMPOTENCY = "Idempotency-Key"


def _uuid(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(raw.strip())
    except ValueError:
        return None


@dataclass(frozen=True)
class OperatorStamp:
    operator_uuid: UUID | None = None
    operator_name: str = ""
    operation_uuid: UUID | None = None
    idempotency_key: UUID | None = None

    @property
    def who(self) -> str:
        if self.operator_name:
            return f"运营：{self.operator_name}"
        return "运营中心" if self.operator_uuid is None else f"运营：{self.operator_uuid}"

    def to_headers(self) -> dict[str, str]:
        h: dict[str, str] = {}
        if self.operator_uuid:
            h[OPERATOR] = str(self.operator_uuid)
        if self.operator_name:
            h[OPERATOR_NAME] = quote(self.operator_name)
        if self.operation_uuid:
            h[OPERATION] = str(self.operation_uuid)
        if self.idempotency_key:
            h[IDEMPOTENCY] = str(self.idempotency_key)
        return h

    @classmethod
    def from_headers(cls, headers: Mapping[str, str]) -> OperatorStamp:
        def get(name: str) -> str | None:
            return headers.get(name) or headers.get(name.lower())

        return cls(
            operator_uuid=_uuid(get(OPERATOR)),
            operator_name=unquote(get(OPERATOR_NAME) or ""),
            operation_uuid=_uuid(get(OPERATION)),
            idempotency_key=_uuid(get(IDEMPOTENCY)),
        )
