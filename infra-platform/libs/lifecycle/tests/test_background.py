"""后台任务：停机时等它们做完，失败、做不完的都有日志。"""

from __future__ import annotations

import asyncio
import gc
import logging

import pytest
from atlas_lifecycle import Background


async def test_shutdown_waits_for_the_work_in_hand() -> None:
    done: list[str] = []
    background = Background()

    async def charge() -> None:
        await asyncio.sleep(0.01)
        done.append("花费")
        background.spawn(release(), name="释放")

    async def release() -> None:
        done.append("释放")

    background.spawn(charge(), name="花费")
    gc.collect()
    await background.settle()
    assert done == ["花费", "释放"] and len(background) == 0


async def test_a_failure_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    background = Background()

    async def broken() -> None:
        raise RuntimeError("连不上")

    background.spawn(broken(), name="累加花费")
    await background.settle()
    assert "累加花费" in caplog.text and "连不上" in caplog.text


async def test_work_that_never_ends_does_not_hold_the_shutdown(
    caplog: pytest.LogCaptureFixture,
) -> None:
    background = Background()
    background.spawn(asyncio.Event().wait(), name="卡住的")
    with caplog.at_level(logging.ERROR):
        await asyncio.wait_for(background.settle(0.02), timeout=2)
    assert "卡住的" in caplog.text and len(background) == 0
