from __future__ import annotations

from atlas_engine.kernel import MiddlewareStack, Slot


def test_order_comes_from_slots_not_from_who_added_first() -> None:
    stack = MiddlewareStack()
    stack.add(Slot.LIMITS, "steps")
    stack.add(Slot.TOOLS, "sandbox")
    stack.add(Slot.SUSPEND, "suspension")
    stack.add(Slot.CONTEXT, "compaction")
    stack.add(Slot.PERMISSION, "permission")
    stack.add(Slot.ASK, "ask")
    stack.add(Slot.SUBAGENTS, "task")
    assert stack.ordered() == [
        "suspension",
        "ask",
        "permission",
        "compaction",
        "sandbox",
        "steps",
        "task",
    ]


def test_same_slot_keeps_the_order_it_was_added_in() -> None:
    caller = MiddlewareStack().add(Slot.TOOLS, "sandbox").add(Slot.SUSPEND, "suspension")
    kernel = MiddlewareStack().add(Slot.TOOLS, "skills").add(Slot.TOOLS, "filesystem")
    kernel.merge(caller)
    assert kernel.ordered() == ["suspension", "skills", "filesystem", "sandbox"]


def test_limits_wrap_the_subagent_tool() -> None:
    assert Slot.LIMITS < Slot.SUBAGENTS
