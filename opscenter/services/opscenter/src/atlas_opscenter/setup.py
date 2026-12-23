"""新租户初始化（c4-model/opscenter/code-setup.html）：运营中心这一侧的编排。

初始化项由各系统定义、在自己的「创建」里执行（运营接口库 SetupItem）；这里只做四件事：

    汇总   逐个问接了租户的系统有哪些初始化项（GET /ops/v1/tenant-setup），短时间缓存
    开关   开通单、注册方案、补做初始化里每一项开不开（SetupSelection）；只认汇总里有的项；
          开通时补全成每一项都写明，存进操作参数（重试用的是发起那一刻的选择）
    先后   各系统「创建」的先后按登记里的依赖（order.SystemOrder）
    结果   每一步「创建」的响应里各项的结果，存进这一步的 result.setup，操作记录里逐项显示

★ 运营中心不存初始化项、不存企业里建出来的东西：只知道每一项做没做、为什么没做。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

from .errors import Invalid
from .gateway import CallFailed, Capability, OpsClient, stamp_of
from .gateway_api import OpsGateway

__all__ = ["SetupCatalog", "SetupItemView", "parse_selection"]

logger = logging.getLogger(__name__)

#: 汇总缓存多久（秒）：系统改了初始化项，最多这么久运营中心看到
_TTL_S = 60.0

#: 新企业装技能的初始化项（系统, 项）：Atlas 按自己的配置装。存量注册方案里的旧写法转成它：
#: 「装默认技能」install_default_skills，以及技能应用原来的初始化项 default_skills（12-09 退役）
SKILLS_ITEM = ("atlas", "skills")
LEGACY_SKILLS_ITEM = ("skill", "default_skills")

Selection = dict[str, dict[str, bool]]


@dataclass(frozen=True)
class SetupItemView:
    system: str
    system_name: str
    code: str
    name: str
    description: str
    default_on: bool

    def view(self) -> dict[str, Any]:
        return {
            "system": self.system,
            "system_name": self.system_name,
            "code": self.code,
            "name": self.name,
            "description": self.description,
            "default_on": self.default_on,
        }


def parse_selection(raw: Any, *, field: str = "setup") -> Selection:
    """{系统编码: {初始化项编码: true / false}}。"""
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise Invalid("VALIDATION_FAILED", "初始化开关要按系统给", field=field)
    out: Selection = {}
    for system, items in raw.items():
        if not isinstance(items, Mapping) or not all(isinstance(v, bool) for v in items.values()):
            raise Invalid(
                "VALIDATION_FAILED", f"系统 {system} 的初始化开关要是「项 → 开 / 关」", field=field
            )
        out[str(system)] = {str(k): bool(v) for k, v in items.items()}
    return out


class SetupCatalog:
    """汇总各系统的初始化项。按系统在进程里缓存 _TTL_S 秒；问不到的系统不缓存，下次再问。"""

    _cache: ClassVar[dict[str, tuple[float, list[SetupItemView]]]] = {}

    def __init__(self, client: OpsClient) -> None:
        self.client = client
        self.registry = client.registry
        self._gateway = OpsGateway(client)

    async def items(self) -> tuple[list[SetupItemView], list[str]]:
        """→ (各系统的初始化项按开通的先后排好, 暂时问不到的系统)。"""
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
        hit = self._cache.get(code)
        now = time.monotonic()
        if hit is not None and now - hit[0] < _TTL_S:
            return hit[1]
        entry = self.registry.get(code)
        assert entry is not None
        try:
            raw = await self._gateway.lifecycle(code, stamp_of(None, None)).setup_items()
        except CallFailed as exc:
            # 还没升级到有初始化接口的系统回 404：当作没有初始化项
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
        self._cache[code] = (now, items)
        return items

    @classmethod
    def forget(cls) -> None:
        cls._cache.clear()

    async def check(self, selection: Selection, *, complete: bool) -> Selection:
        """只认汇总里有的系统和项；complete：补全成每一项都写明（没给的取默认值）。

        问不到的系统：给的开关原样留下（没法核对，也没法补全 —— 它会按自己的默认值做没写明的项）。
        """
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
                raise Invalid("VALIDATION_FAILED", f"系统 {system} 没有初始化项", field="setup")
            bad = sorted(set(switches) - set(known[system]))
            if bad:
                raise Invalid(
                    "VALIDATION_FAILED", f"{system} 没有初始化项：{', '.join(bad)}", field="setup"
                )
            out[system] = dict(switches)
        if complete:
            for system, defaults in known.items():
                merged = {**defaults, **out.get(system, {})}
                out[system] = merged
        return out


def report_of(result: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """一步「创建」的结果里各项的结果（没有初始化项的系统为空）。"""
    if not result:
        return []
    items = result.get("setup")
    return [dict(i) for i in items if isinstance(i, Mapping)] if isinstance(items, list) else []
