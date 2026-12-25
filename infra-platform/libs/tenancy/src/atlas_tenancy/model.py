from __future__ import annotations

from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

__all__ = ["TenantOwned"]


class TenantOwned:
    @declared_attr
    def tenant_uuid(cls) -> Mapped[UUID]:
        return mapped_column(sa.Uuid, nullable=False, index=True)
