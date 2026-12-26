from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from atlas_engine.contracts.events import EventType, TraceEvent

from ..stream.relay import EventRelay

__all__ = ["LiveText"]

_TTL_S = 86_400


def _key(run_id: UUID) -> str:
    return f"atlas:bot:live:{run_id}"


class LiveText:
    def __init__(self, redis: Any, relay: EventRelay) -> None:
        self._redis = redis
        self._relay = relay

    async def read(self, thread_id: UUID, run_id: UUID) -> str:
        held = await self._redis.get(_key(run_id))
        state: dict[str, Any] = json.loads(held) if held else {"at": None, "blocks": {}}
        at, events = await self._relay.events_since(thread_id, state["at"])
        for event in events:
            if event.run_id == run_id and event.depth == 0:
                _take(state, event)
        if at != state["at"]:
            state["at"] = at
            await self._save(run_id, state)
        return "\n\n".join(t for t in state["blocks"].values() if t.strip()).strip()

    async def forget(self, run_id: UUID) -> None:
        held = await self._redis.get(_key(run_id))
        if held:
            await self._save(run_id, {**json.loads(held), "blocks": {}})

    async def _save(self, run_id: UUID, state: dict[str, Any]) -> None:
        await self._redis.set(_key(run_id), json.dumps(state, ensure_ascii=False), ex=_TTL_S)


def _take(state: dict[str, Any], event: TraceEvent) -> None:
    match event.type:
        case EventType.MESSAGE_DELTA:
            if state.pop("ended", False):
                state["blocks"] = {}
            block = str(event.data.get("block", 0))
            state["blocks"][block] = state["blocks"].get(block, "") + event.data["text"]
        case EventType.MESSAGE_COMPLETED | EventType.RUN_RESUMED:
            state["ended"] = True
