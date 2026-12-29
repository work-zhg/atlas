from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar, TypedDict

from atlas_base import current_locale

from .errors import Invalid
from .gateway import CallFailed, Capability, OpsClient, stamp_of
from .gateway_api import OpsGateway
from .i18n import t

__all__ = ["SetupCatalog", "SetupItemView", "parse_selection"]

logger = logging.getLogger(__name__)

_TTL_S = 60.0

SKILLS_ITEM = ("atlas", "skills")
LEGACY_SKILLS_ITEM = ("skill", "default_skills")

Selection = dict[str, dict[str, bool]]

Quota = dict[str, int | None]


class SetupItemOut(TypedDict):
    system: str
    system_name: str
    code: str
    name: str
    description: str
    default_on: bool


@dataclass(frozen=True)
class SetupItemView:
    system: str
    system_name: str
    code: str
    name: str
    description: str
    default_on: bool

    def view(self) -> SetupItemOut:
        return {
            "system": self.system,
            "system_name": self.system_name,
            "code": self.code,
            "name": self.name,
            "description": self.description,
            "default_on": self.default_on,
        }


def parse_selection(raw: Any, *, field: str = "setup") -> Selection:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise Invalid("VALIDATION_FAILED", t("setup.bySystem"), field=field)
    out: Selection = {}
    for system, items in raw.items():
        if not isinstance(items, Mapping) or not all(isinstance(v, bool) for v in items.values()):
            raise Invalid("VALIDATION_FAILED", t("setup.switchShape", system=system), field=field)
        out[str(system)] = {str(k): bool(v) for k, v in items.items()}
    return out


class SetupCatalog:
    _cache: ClassVar[dict[tuple[str, str], tuple[float, list[SetupItemView]]]] = {}

    def __init__(self, client: OpsClient) -> None:
        self.client = client
        self.registry = client.registry
        self._gateway = OpsGateway(client)

    async def items(self) -> tuple[list[SetupItemView], list[str]]:
        life = [e.code for e in self._gateway.systems(Capability.LIFECYCLE)]
        out: list[SetupItemView] = []
        unavailable: list[str] = []
        # 逐个：不同的系统各问各的，问到的缓存起来
        for code in self.registry.order.for_create(life):
            got = await self._of(code)
            if got is None:
                unavailable.append(code)
            else:
                out.extend(got)
        return out, unavailable

    async def _of(self, code: str) -> list[SetupItemView] | None:
        asked = (code, current_locale())
        hit = self._cache.get(asked)
        now = time.monotonic()
        if hit is not None and now - hit[0] < _TTL_S:
            return hit[1]
        entry = self.registry.get(code)
        assert entry is not None
        try:
            raw = await self._gateway.lifecycle(code, stamp_of(None, None)).setup_items()
        except CallFailed as exc:
            if exc.status == 404:
                raw = []
            else:
                logger.warning("问不到 %s 的初始化项：%s", code, exc.message)
                return None
        items = [
            SetupItemView(
                system=code,
                system_name=entry.name,
                code=str(i.get("code")),
                name=str(i.get("name") or i.get("code")),
                description=str(i.get("description") or ""),
                default_on=bool(i.get("default_on", True)),
            )
            for i in raw
            if isinstance(i, Mapping) and i.get("code")
        ]
        self._cache[asked] = (now, items)
        return items

    @classmethod
    def forget(cls) -> None:
        cls._cache.clear()

    async def check(self, selection: Selection, *, complete: bool) -> Selection:
        items, unavailable = await self.items()
        known: dict[str, dict[str, bool]] = {}
        for i in items:
            known.setdefault(i.system, {})[i.code] = i.default_on
        out: Selection = {}
        for system, switches in selection.items():
            if system in unavailable:
                out[system] = dict(switches)
                continue
            if system not in known:
                raise Invalid("VALIDATION_FAILED", t("setup.noItems", system=system), field="setup")
            bad = sorted(set(switches) - set(known[system]))
            if bad:
                raise Invalid(
                    "VALIDATION_FAILED",
                    t("setup.unknownItems", system=system, bad=list(bad)),
                    field="setup",
                )
            out[system] = dict(switches)
        if complete:
            for system, defaults in known.items():
                merged = {**defaults, **out.get(system, {})}
                out[system] = merged
        return out
