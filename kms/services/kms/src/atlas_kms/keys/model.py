from __future__ import annotations

import re
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid4

from atlas_base import utcnow
from atlas_servicekit import UTCDateTime, UUIDType
from sqlalchemy import Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db.base import Base, pk
from ..errors import Conflict, Invalid

__all__ = [
    "Key",
    "KeyCode",
    "KeyStatus",
    "KeyVersion",
    "RotationPolicy",
    "VersionState",
]


class KeyCode(str):
    _FORMAT = re.compile(r"[a-z][a-z0-9]*([.-][a-z0-9]+)*")

    __slots__ = ()

    @classmethod
    def parse(cls, text: str) -> KeyCode:
        code = (text or "").strip()
        if not cls._FORMAT.fullmatch(code) or len(code) > 64:
            raise Invalid(
                "INVALID_KEY_CODE", "密钥编码只支持小写字母、数字、点和连字符，最多 64 个字符"
            )
        return cls(code)


class KeyStatus(StrEnum):
    ENABLED = "enabled"
    DISABLED = "disabled"


class VersionState(StrEnum):
    PRIMARY = "primary"
    ENABLED = "enabled"
    DISABLED = "disabled"
    PENDING_DESTROY = "pending_destroy"
    DESTROYED = "destroyed"


_STATE_TEXT = {
    VersionState.PRIMARY: "主版本",
    VersionState.ENABLED: "可解密",
    VersionState.DISABLED: "已停用",
    VersionState.PENDING_DESTROY: "待销毁",
    VersionState.DESTROYED: "已销毁",
}


class KeyVersion(Base):
    __tablename__ = "kms_key_version"
    __table_args__ = (
        UniqueConstraint("key_uuid", "version", name="uk_key_version"),
        Index("ix_key_version_destroy", "state", "destroy_after"),
    )

    id: Mapped[int] = pk()
    version_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    key_uuid: Mapped[UUID] = mapped_column(UUIDType)
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(16))
    destroy_after: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    state_changed_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    state_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    destroyed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    @property
    def vstate(self) -> VersionState:
        return VersionState(self.state)

    def can_decrypt(self) -> bool:
        return self.vstate in (VersionState.PRIMARY, VersionState.ENABLED)

    def _move(self, frm: VersionState, to: VersionState, actor: UUID | None, now: datetime) -> None:
        if self.vstate is not frm:
            raise Conflict(
                "VERSION_STATE",
                f"v{self.version} 当前状态为「{_STATE_TEXT[self.vstate]}」，不支持该操作",
                state=self.state,
            )
        self.state = to.value
        self.state_changed_by_uuid = actor
        self.state_changed_at = now

    def disable(self, actor: UUID | None, now: datetime) -> None:
        if self.vstate is VersionState.PRIMARY:
            raise Conflict("PRIMARY_VERSION", "主版本不能停用，请先轮换")
        self._move(VersionState.ENABLED, VersionState.DISABLED, actor, now)

    def enable(self, actor: UUID | None, now: datetime) -> None:
        self._move(VersionState.DISABLED, VersionState.ENABLED, actor, now)

    def schedule_destroy(self, at: datetime, actor: UUID | None, now: datetime) -> None:
        if self.vstate is VersionState.PRIMARY:
            raise Conflict("PRIMARY_VERSION", "主版本不能销毁，请先轮换")
        self._move(VersionState.DISABLED, VersionState.PENDING_DESTROY, actor, now)
        self.destroy_after = at

    def cancel_destroy(self, actor: UUID | None, now: datetime) -> None:
        self._move(VersionState.PENDING_DESTROY, VersionState.DISABLED, actor, now)
        self.destroy_after = None


class Key(Base):
    __tablename__ = "kms_key"

    id: Mapped[int] = pk()
    key_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    purpose: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(16), default=KeyStatus.ENABLED.value)
    primary_version: Mapped[int] = mapped_column(Integer)
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    created_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    versions: Mapped[list[KeyVersion]] = relationship(
        primaryjoin="Key.key_uuid == foreign(KeyVersion.key_uuid)",
        lazy="selectin",
        order_by="KeyVersion.version.desc()",
    )

    __mapper_args__ = {"version_id_col": row_version}  # noqa: RUF012

    @property
    def enabled(self) -> bool:
        return self.status == KeyStatus.ENABLED.value

    def version(self, n: int) -> KeyVersion | None:
        return next((v for v in self.versions if v.version == n), None)

    def primary(self) -> KeyVersion:
        v = self.version(self.primary_version)
        assert v is not None and v.vstate is VersionState.PRIMARY, "主版本与版本记录不一致"
        return v

    def rotate(self, now: datetime) -> KeyVersion:
        old = self.primary()
        new = KeyVersion(
            version_uuid=uuid4(),
            key_uuid=self.key_uuid,
            version=max(v.version for v in self.versions) + 1,
            state=VersionState.PRIMARY.value,
            created_at=now,
        )
        old.state = VersionState.ENABLED.value
        old.state_changed_at = now
        self.versions.insert(0, new)
        self.primary_version = new.version
        return new

    @classmethod
    def new(cls, code: str, purpose: str, actor: UUID | None, now: datetime) -> Key:
        key = cls(
            key_uuid=uuid4(),
            code=KeyCode.parse(code),
            purpose=(purpose or "").strip()[:200],
            status=KeyStatus.ENABLED.value,
            primary_version=1,
            created_by_uuid=actor,
            created_at=now,
            updated_at=now,
        )
        key.versions = [
            KeyVersion(
                version_uuid=uuid4(),
                key_uuid=key.key_uuid,
                version=1,
                state=VersionState.PRIMARY.value,
                created_at=now,
            )
        ]
        return key


class RotationPolicy:
    def __init__(self, period_days: int) -> None:
        self.period = timedelta(days=period_days)

    def next_at(self, primary_created_at: datetime) -> datetime:
        return primary_created_at + self.period

    def due(self, primary_created_at: datetime, now: datetime) -> bool:
        return self.next_at(primary_created_at) <= now
