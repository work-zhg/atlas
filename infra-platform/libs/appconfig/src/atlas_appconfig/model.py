from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import utcnow, uuid7

from .i18n import t
from .key import ConfigScope
from .types import ValueType

__all__ = ["DEPLOY", "SYSTEM", "ConfigItem", "ConfigRevision", "VersionConflict"]

SYSTEM = "system"
DEPLOY = "部署"


class VersionConflict(RuntimeError):
    def __init__(self, name: str, expected: int, current: int) -> None:
        super().__init__(
            t("config.changedMeanwhile", name=name, current=current, expected=expected)
        )
        self.name, self.expected, self.current = name, expected, current


@dataclass
class ConfigRevision:
    config_uuid: UUID
    version: int
    value: Any | None
    note: str
    changed_by: str
    created_at: datetime = field(default_factory=utcnow)
    uuid: UUID = field(default_factory=uuid7)


@dataclass
class ConfigItem:
    name: str
    type: ValueType
    scope: ConfigScope = ConfigScope.SYSTEM
    tenant_uuid: UUID | None = None
    value: Any | None = None
    version: int = 1
    description: str = ""
    updated_by: str = SYSTEM
    updated_at: datetime = field(default_factory=utcnow)
    created_at: datetime = field(default_factory=utcnow)
    uuid: UUID = field(default_factory=uuid7)

    @classmethod
    def registered(
        cls, name: str, type: ValueType, description: str, scope: ConfigScope
    ) -> tuple[ConfigItem, ConfigRevision]:
        item = cls(name=name, type=type, scope=scope, description=description)
        return item, ConfigRevision(item.uuid, 1, None, "登记", SYSTEM, item.created_at)

    def for_tenant(self, tenant_uuid: UUID) -> ConfigItem:
        return ConfigItem(
            name=self.name,
            type=self.type,
            scope=self.scope,
            tenant_uuid=tenant_uuid,
            version=0,
            description=self.description,
        )

    @property
    def stored(self) -> bool:
        return self.version > 0

    def change(
        self, value: Any | None, *, expected_version: int, by: str, note: str = ""
    ) -> ConfigRevision:
        if expected_version != self.version:
            raise VersionConflict(self.name, expected_version, self.version)
        checked = None if value is None else self.type.validate(value)
        self.value, self.version, self.updated_by, self.updated_at = (
            checked,
            self.version + 1,
            by,
            utcnow(),
        )
        return ConfigRevision(self.uuid, self.version, checked, note, by, self.updated_at)

    def effective[T](self, default: T, inherited: ConfigItem | None = None) -> T:
        if self.value is not None:
            return self.type.validate(self.value)
        if inherited is not None and inherited.value is not None:
            return inherited.type.validate(inherited.value)
        return default
