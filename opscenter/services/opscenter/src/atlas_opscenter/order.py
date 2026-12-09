"""各系统「创建」的先后（c4-model/opscenter/code-setup.html · SystemOrder）。

按系统登记里声明的依赖（after）排：一个系统排在它依赖的系统之后；没有依赖关系的保持登记顺序（改动
最小）。关闭租户删除时反过来：依赖别人的先删，被依赖的后删；没有依赖关系的同样保持登记顺序。

    登记顺序   用户中心、Atlas、知识库、技能、MCP、模型平台、……
    atlas.after = [modelgateway, skill, mcpgateway]（Atlas 开通时要调它们：装技能、登记 MCP 服务，
                  通用助手要用模型平台加进来的模型）
    开通顺序   用户中心、知识库、技能、MCP、模型平台、Atlas、……

★ 依赖写在登记里，不从系统现问：步骤在发起开通时就要排好，系统暂时连不上也不能影响排序。
★ 登记里有环、依赖了没登记的系统：启动时报错，不带病启动。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

__all__ = ["SystemOrder"]


class _Entry(Protocol):
    @property
    def code(self) -> str: ...

    @property
    def after(self) -> tuple[str, ...]: ...


class SystemOrder:
    def __init__(self, entries: Sequence[_Entry]) -> None:
        self._codes = [e.code for e in entries]
        self._after = {e.code: tuple(e.after) for e in entries}
        for code, deps in self._after.items():
            missing = [d for d in deps if d not in self._after]
            if missing:
                raise ValueError(f"系统登记里 {code} 依赖了没登记的系统：{', '.join(missing)}")
        #: 谁依赖它：删除时它要等这些先删
        self._before = {
            c: tuple(o for o in self._codes if c in self._after[o]) for c in self._codes
        }
        self._create = {c: i for i, c in enumerate(self._sorted(self._after))}
        self._delete = {c: i for i, c in enumerate(self._sorted(self._before))}

    def _sorted(self, waits: dict[str, tuple[str, ...]]) -> list[str]:
        """稳定的拓扑排序：每次取登记顺序里最靠前、要等的都已排好的那个。"""
        left = list(self._codes)
        out: list[str] = []
        while left:
            ready = next((c for c in left if all(d in out for d in waits[c])), None)
            if ready is None:
                raise ValueError(f"系统登记里的依赖有环：{', '.join(left)}")
            out.append(ready)
            left.remove(ready)
        return out

    def for_create(self, codes: Sequence[str]) -> list[str]:
        """这些系统的创建先后（开通、补建、补做初始化）。"""
        return sorted(codes, key=lambda c: self._create[c])

    def for_delete(self, codes: Sequence[str]) -> list[str]:
        """关闭租户时删除的先后：依赖别人的先删。"""
        return sorted(codes, key=lambda c: self._delete[c])
