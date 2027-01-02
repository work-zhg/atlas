from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from atlas_engine.contracts.ledger import (
    NOTICE_ADDED,
    NOTICE_REMOVED,
    Blocks,
    Entry,
    Opening,
    ToolDefinition,
)
from atlas_engine.contracts.model import ModelTraits
from atlas_engine.kernel.context.blocks import note
from atlas_engine.kernel.toolbox import Toolbox
from atlas_engine.kernel.turn import Turn, notice

__all__ = ["PLAN_REMINDER", "OpeningKeeper", "PromptLayer", "ReminderSource"]

PLAN_REMINDER = (
    "【当前为规划模式】只读调研，不要写文件、执行命令或委派 —— 这些调用会被拦下。"
    "弄清楚现状和需求后，用 exit_plan_mode 提交完整计划，由用户批准并选择执行方式。"
    "需求不清楚的地方，先问用户（有 ask_user_question 就用它）。"
)
_PLAN_OVER = "已经退出规划模式，可以写文件、执行命令和委派了。"
_CHANGED = "下面这部分和前面说过的不一样了，以这次为准：\n{text}"
_GONE = "前面说过的「{title}」已经不适用了。"
_ADDED = "新加了这些工具，现在就能用：{names}。"
_REMOVED = "这些工具不能用了（下架了，或者没有权限），不要再调用：{names}。"
_PLAN = "plan_mode"

type ReminderSource = Callable[[Turn], Sequence[tuple[str, str, str]]]


@dataclass(frozen=True)
class PromptLayer:
    name: str
    title: str
    text: str
    brief: bool = False

    @property
    def key(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()[:16] if self.text else ""

    def changed(self) -> str:
        if not self.text:
            return _GONE.format(title=self.title)
        return self.text if self.brief else _CHANGED.format(text=self.text)


class OpeningKeeper:
    def __init__(
        self,
        layers: Sequence[PromptLayer],
        toolbox: Toolbox,
        traits: ModelTraits,
        *,
        version: str = "",
        mode: Callable[[Turn], str] = lambda _turn: "",
        reminders: Sequence[ReminderSource] = (),
        refresh: Mapping[str, Callable[[], Awaitable[str | None]]] | None = None,
    ) -> None:
        self._layers = tuple(layers)
        self._toolbox = toolbox
        self._traits = traits
        self._version = version
        self._mode = mode
        self._reminders = tuple(reminders)
        self._refresh = refresh or {}

    def opening(self, saved: Opening | None) -> Opening:
        if saved is not None and (saved.version, saved.model, saved.protocol) == (
            self._version,
            self._traits.name,
            self._traits.protocol,
        ):
            return saved
        return self.fresh()

    def fresh(self) -> Opening:
        return Opening(
            system="\n\n".join(layer.text for layer in self._layers if layer.text),
            tools=self._toolbox.visible(),
            model=self._traits.name,
            protocol=self._traits.protocol,
            version=self._version,
            told={layer.name: layer.key for layer in self._layers if layer.text},
        )

    async def reopened(self) -> Opening:
        # 逐个：要重新取的只有记忆这一层
        self._layers = tuple([await self._refreshed(layer) for layer in self._layers])
        return self.fresh()

    async def _refreshed(self, layer: PromptLayer) -> PromptLayer:
        refresh = self._refresh.get(layer.name)
        return layer if refresh is None else replace(layer, text=await refresh() or "")

    def notices(self, turn: Turn) -> Entry | None:
        view = turn.view
        told = view.told()
        blocks: Blocks = [
            note(layer.name, layer.changed(), key=layer.key)
            for layer in self._layers
            if told.get(layer.name, "") != layer.key
        ]
        blocks.extend(self._planning(turn, told))
        blocks.extend(
            note(name, text, key=key)
            for source in self._reminders
            for name, key, text in source(turn)
            if told.get(name) != key
        )
        blocks.extend(self._tools(view.tools()))
        return notice(*blocks, run_id=turn.run_id) if blocks else None

    def _planning(self, turn: Turn, told: Mapping[str, str]) -> Blocks:
        planning = self._mode(turn) == "plan"
        if planning == (told.get(_PLAN) == "on"):
            return []
        text, key = (PLAN_REMINDER, "on") if planning else (_PLAN_OVER, "off")
        return [note(_PLAN, text, key=key)]

    def _tools(self, known: Mapping[str, ToolDefinition]) -> Blocks:
        visible = {tool.name: tool for tool in self._toolbox.visible()}
        added = [
            tool
            for name, tool in visible.items()
            if name not in known or known[name].to_json() != tool.to_json()
        ]
        removed = [name for name in known if name not in visible]
        blocks: Blocks = []
        if removed:
            text = _REMOVED.format(names="、".join(removed))
            blocks.append(note("tools", text) | {"type": NOTICE_REMOVED, "tools": removed})
        if added:
            text = _ADDED.format(names="、".join(tool.name for tool in added))
            described = [tool.to_json() for tool in added]
            blocks.append(note("tools", text) | {"type": NOTICE_ADDED, "tools": described})
        return blocks
