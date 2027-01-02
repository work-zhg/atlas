from __future__ import annotations

import logging
from dataclasses import replace

from atlas_engine.contracts.calls import calls_in, with_own_ids
from atlas_engine.contracts.errors import (
    CONTEXT_TOO_LONG,
    ContextOverflow,
    ModelEmptyResponse,
    ModelRefused,
)
from atlas_engine.contracts.model import Model, ModelRequest, Redials, Reply, StopReason, Usage
from atlas_engine.i18n import t
from atlas_engine.kernel.context.blocks import note
from atlas_engine.kernel.gates.context import ContextGate
from atlas_engine.kernel.page import PageWriter
from atlas_engine.kernel.turn import Turn, notice

__all__ = ["Asker"]

logger = logging.getLogger(__name__)

KEEP_GOING = "刚才的回答是空的。请继续：做完剩下的步骤，或者把结果告诉用户。"
_MIN_RAISED = 8_192


class Asker:
    def __init__(
        self, model: Model, page: PageWriter, context: ContextGate, *, max_output: int
    ) -> None:
        self._model = model
        self._page = page
        self._context = context
        self._max_output = max_output
        self.spent = Usage()

    async def ask(self, turn: Turn) -> Reply:
        self.spent = Usage()
        redials = Redials()
        allowed = self._max_output
        raised = shrunk = nudged = False
        # 逐个：上一次没问成，才换个办法再问
        while True:
            self._page.asking()
            try:
                reply = await self._once(turn, allowed, redials)
            except ContextOverflow:
                reply = None
            if reply is None or reply.stop is StopReason.WINDOW_FULL:
                self._page.retract("too_long")
                if shrunk or not await self._context.shrink(turn):
                    raise ContextOverflow(CONTEXT_TOO_LONG)
                shrunk = True
                continue
            if reply.stop is StopReason.REFUSED:
                self._page.retract("refused")
                raise ModelRefused(t("model.refused"))
            if reply.stop is StopReason.MAX_OUTPUT:
                more = self._more(allowed)
                if raised or more <= allowed:
                    return replace(reply, content=_spoken(reply), spent=self.spent)
                logger.info("回答写到上限 %d 被截断，调到 %d 再问一次", allowed, more)
                self._page.retract("max_output")
                raised, allowed = True, more
                continue
            if reply.calls or reply.text.strip():
                known = {call.id for entry in turn.entries for call in calls_in(entry.content)}
                return replace(reply, content=with_own_ids(reply.content, known), spent=self.spent)
            self._page.retract("empty")
            if nudged:
                raise ModelEmptyResponse(t("model.noReply"))
            nudged = True
            await turn.add(notice(note("continue", KEEP_GOING), run_id=turn.run_id))

    async def _once(self, turn: Turn, allowed: int, redials: Redials) -> Reply:
        request = ModelRequest(
            turn.view.render(),
            system=turn.opening.system,
            tools=turn.opening.tools,
            max_output=allowed,
            redials=redials,
        )
        async for piece in self._model.stream(request):
            if isinstance(piece, Reply):
                self.spent = self.spent.plus(piece.spent)
                return piece
            self._page.piece(piece)
        raise RuntimeError("问模型的流结束了，却没有给出回答")

    def _more(self, allowed: int) -> int:
        cap = self._model.traits.max_output or allowed * 2
        return min(max(allowed * 2, _MIN_RAISED), cap)


def _spoken(reply: Reply) -> list[dict[str, object]]:
    return [block for block in reply.content if block.get("type") == "text"]
