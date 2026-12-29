from __future__ import annotations

from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["ManagedRepo"]


class ManagedRepo(TenantOwned, Timestamps, Base):
    __tablename__ = "cr_repo"

    id: Mapped[int] = pk()
    repo_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    app: Mapped[str] = mapped_column(Text, nullable=False)
    app_key: Mapped[str] = mapped_column(Text, nullable=False)
    instance_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    remote_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    branch: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        Index("uk_cr_repo_app_key", "tenant_uuid", "app", "app_key", unique=True),
        Index("uk_cr_repo_path", "instance_uuid", "path", unique=True),
        Index(
            "uk_cr_repo_remote",
            "instance_uuid",
            "remote_id",
            unique=True,
            postgresql_where=text("remote_id IS NOT NULL"),
        ),
    )
