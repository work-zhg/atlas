from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any
from urllib.parse import quote, unquote
from uuid import UUID

from atlas_base import localize
from pydantic import BeforeValidator

from .i18n import t

__all__ = [
    "IDEMPOTENCY",
    "OPENED_BY_CENTER",
    "OPERATION",
    "OPERATOR",
    "OPERATOR_NAME",
    "OperatorName",
    "OperatorStamp",
]

OPERATOR = "X-Ops-Operator"
OPERATOR_NAME = "X-Ops-Operator-Name"
OPERATION = "X-Ops-Operation"
IDEMPOTENCY = "Idempotency-Key"

_CENTER = "运营中心"
_STAFF = "运营："
OPENED_BY_CENTER = "运营中心（开通租户）"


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
            return _STAFF + self.operator_name
        return _CENTER if self.operator_uuid is None else f"{_STAFF}{self.operator_uuid}"

    @staticmethod
    def shown(who: str) -> str:
        if who == _CENTER:
            return t("operator.center")
        if who == OPENED_BY_CENTER:
            return t("operator.opening")
        name = who.removeprefix(_STAFF)
        return who if name == who else t("operator.named", name=name)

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


def _shown(value: Any) -> Any:
    return localize(OperatorStamp.shown(value)) if isinstance(value, str) else value


OperatorName = Annotated[str, BeforeValidator(_shown)]
