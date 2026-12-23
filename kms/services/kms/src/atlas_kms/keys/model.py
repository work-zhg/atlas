"""密钥与版本（c4-model/kms/code-keys.html）：一把密钥从建到销毁。

一把密钥对应一个用途，编码只是名字（例如 model.account），KMS 不解析它，也不记它属于哪个系统；
编码写在调用方的代码里、也写在每条密文开头，所以建好不能改。

真正参与加解密的是版本：每个版本一份 32 字节的材料（密钥材料领域生成和保管，这里只记状态）。
任何时刻只有一个主版本，新加密都用它；轮换 = 生成新版本当主版本，旧主版本变「可解密」。

    主版本 ──轮换──▶ 可解密 ──停用──▶ 已停用 ──计划销毁──▶ 待销毁 ──到期──▶ 已销毁
                        ◀──恢复──         ◀────撤销────

★ 主版本不能停用或销毁：要停先轮换出新的。
★ 版本行销毁后保留：带着已销毁版本号来的请求能明确回「已销毁」，审计里的版本号也还对得上。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, ClassVar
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
    """密钥的名字：小写字母、数字、点和连字符，如 model.account。KMS 不解析它，建好不能改。"""

    _FORMAT = re.compile(r"[a-z][a-z0-9]*([.-][a-z0-9]+)*")

    __slots__ = ()

    @classmethod
    def parse(cls, text: str) -> KeyCode:
        code = (text or "").strip()
        if not cls._FORMAT.fullmatch(code) or len(code) > 64:
            raise Invalid("INVALID_KEY_CODE", "密钥编码只能用小写字母、数字、点和连字符（最长 64）")
        return cls(code)


class KeyStatus(StrEnum):
    ENABLED = "enabled"
    #: 整把密钥停用：所有版本的加密、解密、换新都拒（应急用）
    DISABLED = "disabled"


class VersionState(StrEnum):
    #: 新加密都用它；也能解密
    PRIMARY = "primary"
    #: 只解密、换新
    ENABLED = "enabled"
    #: 都拒，可以恢复
    DISABLED = "disabled"
    #: 都拒，到期由定时任务销毁，可以撤销
    PENDING_DESTROY = "pending_destroy"
    #: 材料已删，永远解不开
    DESTROYED = "destroyed"


_STATE_TEXT = {
    VersionState.PRIMARY: "主版本",
    VersionState.ENABLED: "可解密",
    VersionState.DISABLED: "已停用",
    VersionState.PENDING_DESTROY: "待销毁",
    VersionState.DESTROYED: "已销毁",
}


class KeyVersion(Base):
    """密钥版本：只有状态，没有材料（材料在 kms_key_material）。"""

    __tablename__ = "kms_key_version"
    __table_args__ = (
        # 一把密钥的版本号不重复：两个副本同时轮换只有一个成功
        UniqueConstraint("key_uuid", "version", name="uk_key_version"),
        # 定时任务找到期该销毁的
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
                f"v{self.version} 现在是「{_STATE_TEXT[self.vstate]}」，不能这样改",
                state=self.state,
            )
        self.state = to.value
        self.state_changed_by_uuid = actor
        self.state_changed_at = now

    def disable(self, actor: UUID | None, now: datetime) -> None:
        if self.vstate is VersionState.PRIMARY:
            raise Conflict("PRIMARY_VERSION", "主版本不能停用：要停先轮换出一个新的")
        self._move(VersionState.ENABLED, VersionState.DISABLED, actor, now)

    def enable(self, actor: UUID | None, now: datetime) -> None:
        self._move(VersionState.DISABLED, VersionState.ENABLED, actor, now)

    def schedule_destroy(self, at: datetime, actor: UUID | None, now: datetime) -> None:
        """只能销毁已停用的版本：先停用能看出还有没有人在用。"""
        if self.vstate is VersionState.PRIMARY:
            raise Conflict("PRIMARY_VERSION", "主版本不能销毁：要停先轮换出一个新的")
        self._move(VersionState.DISABLED, VersionState.PENDING_DESTROY, actor, now)
        self.destroy_after = at

    def cancel_destroy(self, actor: UUID | None, now: datetime) -> None:
        self._move(VersionState.PENDING_DESTROY, VersionState.DISABLED, actor, now)
        self.destroy_after = None


class Key(Base):
    """密钥（聚合根）。版本随密钥一起加载（selectin），按版本号从新到旧。"""

    __tablename__ = "kms_key"

    id: Mapped[int] = pk()
    key_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    purpose: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(16), default=KeyStatus.ENABLED.value)
    primary_version: Mapped[int] = mapped_column(Integer)
    #: 乐观锁：每次保存 +1
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    created_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    # ★ 不建外键：用 foreign() 标出引用列，追加的新版本 flush 时自动带上 key_uuid
    versions: Mapped[list[KeyVersion]] = relationship(
        primaryjoin="Key.key_uuid == foreign(KeyVersion.key_uuid)",
        lazy="selectin",
        order_by="KeyVersion.version.desc()",
    )

    __mapper_args__: ClassVar[dict[str, Any]] = {"version_id_col": row_version}

    @property
    def enabled(self) -> bool:
        return self.status == KeyStatus.ENABLED.value

    def version(self, n: int) -> KeyVersion | None:
        return next((v for v in self.versions if v.version == n), None)

    def primary(self) -> KeyVersion:
        v = self.version(self.primary_version)
        assert v is not None and v.vstate is VersionState.PRIMARY, "主版本和版本行对不上"
        return v

    def rotate(self, now: datetime) -> KeyVersion:
        """生成新版本当主版本，旧主版本变可解密。版本号取已有最大的 +1。"""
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
        """建密钥，同时有 v1 当主版本（材料由调用方另外生成）。"""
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
    """自动轮换：全平台统一的周期（KMS 配置，默认 365 天），不按密钥设。"""

    def __init__(self, period_days: int) -> None:
        self.period = timedelta(days=period_days)

    def next_at(self, primary_created_at: datetime) -> datetime:
        return primary_created_at + self.period

    def due(self, primary_created_at: datetime, now: datetime) -> bool:
        return self.next_at(primary_created_at) <= now
